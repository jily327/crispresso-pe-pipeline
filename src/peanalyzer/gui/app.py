"""Loopback-only authenticated presentation API and bundled static viewer."""
from contextlib import asynccontextmanager
import secrets
from pathlib import Path
from urllib.parse import urlsplit, quote

from fastapi import FastAPI, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from peanalyzer import __version__
from peanalyzer.workflow import software_identity
from peanalyzer.gui.projection import fields
from peanalyzer.workflow_storage import WorkflowError
from peanalyzer.gui.workspace import WorkspaceStore, ViewerError
from peanalyzer.gui.models import (Capabilities, Registration, OpenRequest, WorkspaceView,
    ObservationPage, AllelePage, ErrorEnvelope, ErrorDetail)

BASE = '9e9a51fb20e56a3421fdfa156375170cd6b257dc'


def create_app(registrations=(), token=None, *, setup_files=(), setup_archives=(), setup_output_roots=(), runtime=None, recovery_workspaces=(), upload_root=None, workspace_library_roots=()):
    token=token or secrets.token_urlsafe(32)
    registrations=list(registrations)
    store=WorkspaceStore(registrations,workspace_library_roots)
    from peanalyzer.gui.drafts import DraftStore, SetupReferences
    from peanalyzer.gui.setup_models import (SetupCapabilities, DraftView, DraftPatch,
        DraftRevision, DraftValidation, PlanPreview, SetupFile, WorkbookImport)
    from peanalyzer.gui.setup_validation import BASE as SETUP_BASE
    references=SetupReferences(setup_files,setup_archives,setup_output_roots)
    from peanalyzer.gui.uploads import UploadStore
    uploads=UploadStore(upload_root or Path.home()/'.local/share/peanalyzer/uploads',references)
    drafts=DraftStore(references,[path for _,path in store.registrations.values()])
    from peanalyzer.gui.jobs import JobStore
    from peanalyzer.gui.job_models import JobSubmission, JobView, JobEvents, CancelRequest
    jobs=JobStore(drafts,store,runtime)
    from peanalyzer.gui.recovery import RecoveryStore
    from peanalyzer.gui.recovery_models import RecoveryOpen, RecoverySelection, RecoveryRequest, RecoveryView
    recovery=RecoveryStore([*[p for _,p in registrations],*recovery_workspaces],jobs,store)
    @asynccontextmanager
    async def lifespan(app):
        yield
        import asyncio
        app.state.projects.pause.set()
        await asyncio.to_thread(jobs.close)
    app=FastAPI(lifespan=lifespan,title='JADE verified result viewer',docs_url=None,redoc_url=None,openapi_url=None)
    app.state.store=store
    app.state.jobs=jobs
    app.state.recovery=recovery
    app.state.drafts=drafts
    app.state.uploads=uploads
    app.state.token=token

    def error(code,detail,stage_id=None,status=409):
        messages={
            'WORKER_BUSY':'Another analysis is active. No job was queued.',
            'RUN_UNAVAILABLE':'Scientific execution is not configured for this local server.',
            'JOB_NOT_FOUND':'This job is not available in this application session.',
            'DRAFT_LOCKED':'This draft belongs to an accepted analysis.',
            'OUTPUT_CHANGED':'The output destination changed. New execution was refused.',
            'PLAN_IDENTITY_CHANGED':'Review the changed plan before Run.',
            'SCIENTIFIC_IDENTITY_CHANGED':'The reviewed scientific identity changed.',
            'INPUT_CHANGED':'Accepted inputs changed before execution.',
            'DRAFT_NOT_FOUND':'This draft no longer exists.',
            'STALE_DRAFT_REVISION':'The draft changed. Reload before validating.',
            'DRAFT_NOT_VALIDATED':'Validate the current draft before Review.',
            'DRAFT_INPUT_CHANGED':'Inputs or destination changed. Validate the draft again.',
            'INVALID_FILE_REFERENCE':'Select an input registered by the local launcher.',
            'UNAUTHORIZED':'Open the local launcher URL to authorize this viewer.',
            'UNSAFE_ORIGIN':'This request did not come from the local viewer.',
            'WORKSPACE_CHANGED':'The workspace changed. Results have been hidden; reopen to verify.',
            'STALE_STAGE_IDENTITY':'The workspace has a stale scientific identity. Backend-managed recalculation is required.',
            'INCOMPLETE_WORKSPACE':'This folder is not a completed PEAnalyzer workspace.',
            'WORKSPACE_NOT_FOUND':'The registered workspace could not be found.',
            'UNVERIFIED_ARTIFACT':'This artifact is not available through the verified inventory.',
        }
        return JSONResponse(ErrorEnvelope(error=ErrorDetail(code=code,message=messages.get(code,'Workspace verification failed. Scientific results are unavailable.'),
            detail=detail,stage_id=stage_id)).model_dump(),status_code=status)

    @app.middleware('http')
    async def local_boundary(request,call_next):
        host=request.headers.get('host','')
        hostname=urlsplit('http://'+host).hostname
        origin=request.headers.get('origin')
        if hostname not in ('127.0.0.1','localhost','::1') or (origin and origin != 'http://'+host):
            return error('UNSAFE_ORIGIN','Only same-origin loopback requests are allowed',status=403)
        if request.url.path.startswith('/api/') and not secrets.compare_digest(request.headers.get('x-viewer-token',''),token):
            return error('UNAUTHORIZED','Missing or invalid local session token',status=401)
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.exception_handler(WorkflowError)
    async def workflow_error(request,exc):
        return error(exc.code,str(exc),exc.stage_id)

    @app.exception_handler(RequestValidationError)
    async def request_error(request,exc):
        return error('INVALID_REQUEST','Request does not match the viewer contract',status=422)

    @app.exception_handler(ValueError)
    @app.exception_handler(OSError)
    async def invalid(request,exc):
        return error('VERIFICATION_FAILED',str(exc))

    @app.get('/api/v1/capabilities',response_model=Capabilities)
    def capabilities():
        return Capabilities(package_version=__version__,backend_base=BASE,viewer_software=fields(software_identity().model_dump()),
            result_contracts=['m7-v1','m4-v1','m5-v1','m6-v1','intended-sites-v1.1','empty-nuclease-control-v1','indel-nuclease-multicopy-v1','indel-nuclease-v1','indel-nuclease-stats-v1','indel-nuclease-report-v1'],
            analysis_modes=['precise_edit','indel_nuclease'],screens=['Overview','Samples','QC','Statistics','Provenance'])

    @app.get('/api/v1/workspaces',response_model=list[Registration])
    def catalog():
        return store.catalog()

    @app.post('/api/v1/workspace-library/refresh')
    def refresh_library(body:CancelRequest=CancelRequest()):
        result=store.refresh_library()
        with store.lock:
            paths=tuple(path for _,path in store.registrations.values())
        with drafts.lock:
            drafts.protected=tuple(dict.fromkeys((*drafts.protected,*paths)))
        return result

    @app.post('/api/v1/workspaces/{workspace_id}/reveal')
    def reveal_workspace(workspace_id:str,body:CancelRequest=CancelRequest()):
        from peanalyzer.gui.desktop import reveal_output
        return reveal_output(store.get(workspace_id).root)

    @app.get('/api/v1/jobs/{job_id}/desktop')
    def job_desktop(job_id:str):
        jobs.get(job_id)
        with jobs.lock:
            return jobs.desktop_results.get(job_id,{'ok':True,'message':''})

    @app.post('/api/v1/workspaces/open',response_model=WorkspaceView)
    def open_workspace(body:OpenRequest):
        try:
            return store.open(body.registration_id)
        except (ValueError,OSError) as exc:
            with store.lock:
                if body.registration_id in store.discovered:
                    label,path=store.registrations[body.registration_id]
                    label=label.split(' · Detected')[0].split(' · Incomplete')[0]
                    state='Incomplete — use Recovery' if getattr(exc,'code',None)=='INCOMPLETE_WORKSPACE' else 'Detected — incompatible with this PEAnalyzer viewer'
                    store.registrations[body.registration_id]=(label+' · '+state,path)
            raise

    @app.get('/api/v1/workspaces/{workspace_id}',response_model=WorkspaceView)
    def view(workspace_id:str):
        return store.get(workspace_id).view

    @app.get('/api/v1/workspaces/{workspace_id}/check', status_code=204)
    def check_workspace(workspace_id: str):
        store.check(workspace_id)
        return Response(status_code=204)

    @app.get('/api/v1/workspaces/{workspace_id}/export')
    def export_status(workspace_id:str):
        return store.export_status(workspace_id)

    @app.get('/api/v1/workspaces/{workspace_id}/workbook')
    def workbook(workspace_id:str):
        from hashlib import sha256
        from peanalyzer.workflow_storage import owned, load
        from peanalyzer.workflow_models import Plan
        from peanalyzer.gui.summary_workbook import filename
        item=store.get(workspace_id)
        status=store.export_status(workspace_id)
        if status['state'] not in ('CONTENTS_MATCH','UNCHANGED'):
            return error('UNVERIFIED_EXPORT','Workbook unavailable or changed')
        name=filename(load(owned(item.root,'workflow/plan.json'),Plan))
        data=owned(item.root,name).read_bytes()
        if sha256(data).hexdigest()!=status['sha256']:
            return error('UNVERIFIED_EXPORT','Workbook changed')
        return Response(data,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition':f'attachment; filename="{name}"'})

    @app.get('/api/v1/workspaces/{workspace_id}/observations',response_model=ObservationPage)
    def observations(workspace_id:str,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200),
                     sample_id:str|None=None,series_id:str|None=None):
        rows=store.get(workspace_id).view.observations
        rows=[r for r in rows if (sample_id is None or r.sample_id==sample_id) and (series_id is None or r.series_id==series_id)]
        return ObservationPage(items=rows[offset:offset+limit],offset=offset,limit=limit,total=str(len(rows)))

    @app.get('/api/v1/workspaces/{workspace_id}/alleles/{sample_id}',response_model=AllelePage)
    def alleles(workspace_id:str,sample_id:str,offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=100)):
        item=store.get(workspace_id)
        if sample_id not in item.alleles:
            raise ViewerError('UNSUPPORTED_DETAIL','Typed alleles are available for nuclease samples only')
        rows,source=item.alleles[sample_id]
        return AllelePage(items=rows[offset:offset+limit],offset=offset,limit=limit,total=str(len(rows)),source=source)

    @app.get('/api/v1/workspaces/{workspace_id}/artifacts/{artifact_id}')
    def download(workspace_id:str,artifact_id:str):
        source,data=store.download(workspace_id,artifact_id)
        return Response(data,media_type='application/octet-stream',headers={
            'Content-Disposition':"attachment; filename*=UTF-8''"+quote(Path(source.name).name,safe=''),
            'X-Artifact-SHA256':source.sha256,'Content-Security-Policy':"sandbox; default-src 'none'"})

    @app.get('/api/v1/setup/capabilities',response_model=SetupCapabilities)
    def setup_capabilities():
        return SetupCapabilities(backend_base=SETUP_BASE,files=list(references.entries.values()),run_available=jobs.available,recovery_available=jobs.available)

    @app.get('/api/v1/setup/samples/template')
    def sample_template():
        from peanalyzer.gui.sample_workbook import template
        return Response(template(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={'Content-Disposition':'attachment; filename="PEAnalyzer-samples-v1.xlsx"'})

    @app.post('/api/v1/setup/samples/import',response_model=WorkbookImport)
    async def import_samples(request:Request,profile:str=Query(pattern='^(qi_hitom_v1|custom)$')):
        import asyncio
        from peanalyzer.gui.sample_workbook import parse, receive_workbook
        data=await receive_workbook(request)
        return await asyncio.to_thread(parse,data,profile)

    @app.post('/api/v1/setup/uploads/fastq',response_model=SetupFile)
    async def upload_fastq(request:Request, filename:str=Query(min_length=1,max_length=255)):
        return await uploads.receive(request, filename)

    @app.post('/api/v1/drafts',response_model=DraftView)
    def create_draft():
        return drafts.create()

    @app.get('/api/v1/drafts/{draft_id}',response_model=DraftView)
    def get_draft(draft_id:str):
        return drafts.get(draft_id)

    @app.patch('/api/v1/drafts/{draft_id}',response_model=DraftView)
    def patch_draft(draft_id:str,body:DraftPatch):
        return drafts.patch(draft_id,body)

    @app.post('/api/v1/drafts/{draft_id}/validate',response_model=DraftValidation)
    def validate_draft(draft_id:str,body:DraftRevision):
        return drafts.validate(draft_id,body.revision)

    @app.get('/api/v1/drafts/{draft_id}/preview',response_model=PlanPreview)
    def preview_draft(draft_id:str,revision:int=Query(ge=0)):
        return drafts.preview(draft_id,revision)

    @app.delete('/api/v1/drafts/{draft_id}')
    def delete_draft(draft_id:str,revision:int=Query(ge=0)):
        drafts.delete(draft_id,revision)
        return Response(status_code=204)

    @app.post('/api/v1/jobs',response_model=JobView)
    def submit_job(body:JobSubmission):
        return jobs.submit(body)

    @app.get('/api/v1/jobs',response_model=list[JobView])
    def list_jobs():
        return jobs.catalog()

    @app.get('/api/v1/jobs/{job_id}',response_model=JobView)
    def get_job(job_id:str):
        return jobs.get(job_id)

    @app.get('/api/v1/jobs/{job_id}/events',response_model=JobEvents)
    def job_events(job_id:str,after:int=Query(0,ge=0),limit:int=Query(200,ge=1,le=1000)):
        return jobs.events(job_id,after,limit)

    @app.post('/api/v1/jobs/{job_id}/cancel',response_model=JobView)
    def cancel_job(job_id:str,body:CancelRequest=CancelRequest()):
        return jobs.cancel(job_id)

    @app.get('/api/v1/recovery/workspaces',response_model=list[Registration])
    def recovery_catalog():return recovery.catalog()

    @app.post('/api/v1/recovery',response_model=RecoveryView)
    def recovery_open(body:RecoveryOpen):return recovery.open(body.registration_id)

    @app.post('/api/v1/jobs/{job_id}/recovery',response_model=RecoveryView)
    def recovery_job(job_id:str,body:CancelRequest=CancelRequest()):return recovery.from_job(job_id)

    @app.post('/api/v1/recovery/{recovery_id}/preview',response_model=RecoveryView)
    def recovery_preview(recovery_id:str,body:RecoverySelection):
        return recovery.preview(recovery_id,body.revision,body.force)

    @app.post('/api/v1/recovery/{recovery_id}/execute',response_model=JobView)
    def recovery_execute(recovery_id:str,body:RecoveryRequest):return recovery.execute(recovery_id,body)

    @app.post('/api/v1/recovery/{recovery_id}/open',response_model=WorkspaceView)
    def recovery_results(recovery_id:str,body:CancelRequest=CancelRequest()):return recovery.open_results(recovery_id)

    from peanalyzer.gui.project_api import install
    install(app,jobs,uploads)
    static=Path(__file__).parent/'static'
    if static.is_dir():
        app.mount('/',StaticFiles(directory=static,html=True),name='viewer')
    return app
