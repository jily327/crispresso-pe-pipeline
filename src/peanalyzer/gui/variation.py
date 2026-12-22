"""Descriptive exact sequence concordance. No inference of chromosome or cause."""
from collections import Counter

from peanalyzer.backend.intended_sites import iter_alleles
from peanalyzer.pe_reference import native_reference
from peanalyzer.workflow_storage import owned, sha
from .scientific_projection import panel


LIMITATION = ('Full-length exact concordance with supplied intended references only. '
              'A match does not establish chromosome origin. A mismatch does not establish an editing byproduct. '
              'Partial alignments and complex changes may be unassessable. Native counts are unchanged.')


def classify(query, current, peers):
    if not peers or not query or len(query)!=len(current) or set(query)-set('ACGT'):
        return 'Not assessable'
    if query==current:
        return 'No extra sequence difference'
    matches = peers.count(query)
    if matches>1:
        return 'Ambiguous'
    if matches==1:
        return 'Consistent with known reference variation'
    if any(len(peer)!=len(query) for peer in peers):
        return 'Not assessable'
    return 'Not explained by provided references'


def variations(root, targets, runs, read, *, explicit=False):
    plans = {t.copy_name:native_reference(t) for t in targets}
    for run in runs:
        if not run.run_id.startswith('comparator/') or run.recount!='PASS':
            continue
        files = {f.role:f.source for f in run.files}
        source = files['alleles']
        current = run.run_id.split('/',1)[1]
        counts = Counter()
        try:
            info = read(files['info'].name)
            original = info['results']['refs']['Prime-edited']['sequence']
            peers = [p.backend.prime_edited_sequence for key,p in plans.items()
                     if key!=current and p.orientation in ('forward','reverse')]
            if len(peers)!=len(targets)-1:
                peers = []
            path = owned(root,source.name)
            if sha(path)!=source.sha256 or info['running_info']['allele_frequency_table_zip_filename']!=path.name:
                raise ValueError('Source changed')
            for row in iter_alleles(path.parent,info['running_info']):
                if row['Reference_Name']=='Prime-edited':
                    query=row['Aligned_Sequence'].replace('-','')
                    label=classify(query,original,peers)
                    if explicit:
                        label={'Consistent with known reference variation':'Full-length exact concordance',
                               'Not explained by provided references':'Not explained by supplied references'}.get(label,label)
                    counts[label] += int(row['#Reads'])
            if sha(path)!=source.sha256:
                raise ValueError('Source changed')
        except (OSError,ValueError,KeyError,TypeError):
            counts.clear()
        yield panel(run.sample_id,run.target,'Reference variation',run.run_id,
                    'ASSESSED' if counts else 'NOT_ASSESSABLE',source,evidence=dict(counts),
                    definition=LIMITATION)
