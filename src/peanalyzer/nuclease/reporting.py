"""Nuclease presentation of stored results, without variant calling or inference."""
import html

def extend_html(page,spec):
    from peanalyzer.reporting import _table,percentage,canonical
    start=page.index('<h2>Measurement definitions</h2>');end=page.index('<h2>Biological sample summaries</h2>',start)
    definition='<h2>Measurement definitions</h2><p>Indel/nuclease mode. CRISPResso2 2.3.4 is the authoritative variant caller. Primary indel fraction counts each aligned read with n_inserted &gt; 0 OR n_deleted &gt; 0 once, divided by authoritative aligned reads. Substitutions remain enabled. Biological samples, never reads, are inference units. Net size is inserted minus deleted bases within the CRISPResso quantification-window contract.</p>'
    page=page[:start]+definition+page[end:]
    parts=['<h2>Nuclease evidence</h2><p>The selected quantification window and physical cut geometry are recorded for each result below.</p>']
    for result in spec['nuclease_results']:
        parts.append('<h3>'+html.escape(result['sample_id']+' / '+result['target_id'])+'</h3>')
        if result['metric_contract_version']=='empty-nuclease-control-v1':
            parts.append('<p>Empty negative control. Zero prepared read pairs. Editing is not assessable.</p>')
            continue
        if result['metric_contract_version'] == 'indel-nuclease-multicopy-v1':
            parts.append('<p>Each merged read contributes once to the combined assessable population. Confident copy estimates require two flanking SNP markers against every alternate copy and no conflicting marker. Copy-ambiguous reads contribute only when all reference-specific window calls agree.</p>')
            window_rows = [dict(copy=name,measurement=w.get('selected_window','explicit'),
                                coordinates=w['coordinates'],role='primary' if w.get('selected_window')=='W2' else 'exploratory' if w.get('selected_window') else 'specified')
                           for name,w in result['windows'].items()]
            parts.append(_table('Window by genomic copy',window_rows,['copy','measurement','coordinates','role']))
            pop = result['population']
            parts.append(_table('Physical read population',[pop],list(pop)))
            rows = [dict(population=label,
                         **(group['metrics']['indel_fraction'] if group['status']=='REPORTABLE'
                            else dict(numerator=None, denominator=None, fraction=None)),
                         status=group['status'], reason_codes=group.get('reason_codes', []))
                    for label,group in [('Combined',result['combined']),*result['copies'].items()]]
            parts.append(_table('Indel fraction among assessable reads',rows,['population','numerator','denominator','fraction','status','reason_codes']))
            continue
        window=result['provenance']['scientific_identity']['resolved_window']
        label=window.get('selected_window','explicit')
        parts.append('<p>Selected window: '+html.escape(label)+'; zero-based inclusive coordinates: '+html.escape(window['coordinates'])+'.</p>')
        rows=[dict(metric=k,**v,percentage=percentage(v['fraction'])) for k,v in result['metrics'].items()]
        parts.append(_table('Exact CRISPResso-derived counts',rows,['metric','numerator','denominator','fraction','percentage']))
        parts.append(_table('Scientific configuration',[result['provenance']['scientific_identity']],list(result['provenance']['scientific_identity'])))
        parts.append(_table('Backend population and provenance',[dict(identity_mechanism=result['identity_mechanism'],
            backend_input_reads=result['backend_input_reads'],reads_after_preprocessing=result['reads_after_preprocessing'],
            aligned_reads=result['aligned_reads'],unaligned_reads=result['unaligned_reads'],class_counts=result['class_counts'],
            crispresso_version=result['provenance']['crispresso_version'],declared_qualified_runtime=result['provenance']['runtime_digest'])],
            ['identity_mechanism','backend_input_reads','reads_after_preprocessing','aligned_reads','unaligned_reads','class_counts','crispresso_version','declared_qualified_runtime']))
        sizes=[dict(net_delta_bp=k,**v) for k,v in result['fraction_of_indel_reads_by_net_size'].items()]
        parts.append(_table('Fraction of indel reads by NET size',sizes,['net_delta_bp','numerator','denominator','fraction']))
        alleles=sorted(result['alleles'],key=lambda a:(-a['reads'],canonical(a['authoritative_fields'])))
        rows=[dict(**a['authoritative_fields'],net_delta_bp=a['net_delta_bp'],product_class=a['product_class']) for a in alleles[:20]]
        parts.append(_table('Top 20 CRISPResso allele rows; all rows retained in source/result.json',rows,
            ['Aligned_Sequence','Reference_Sequence','#Reads','%Reads','n_inserted','n_deleted','n_mutated','net_delta_bp','Read_Status','Reference_Name','product_class']))
        parts.append('<ul>'+''.join('<li>'+html.escape(s)+'</li>' for s in result['limitations'])+'</ul>')
    page=page.replace('<li>Copy metrics are routing-conditioned.</li>', '<li>Single-copy nuclease identity is experimental; all prepared pairs enter the backend.</li>')
    page=page.replace('<li>M4 upstream observability and read-geometry limitations remain upstream.</li>', '<li>CRISPResso preprocessing and alignment acceptance determine backend attrition.</li>')
    return page.replace('</main>', ''.join(parts)+'</main>')
