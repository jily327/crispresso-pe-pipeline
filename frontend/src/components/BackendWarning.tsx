import type { BackendNotice } from '../models/jobs';

export function BackendWarning({
  notice,
  onQC,
}: {
  notice: BackendNotice | null;
  onQC: (id?: string) => void;
}) {
  if (!notice) return null;
  return (
    <section role="alert" className="error-panel" aria-label="Backend execution warning">
      <h2>Completed with warnings</h2>
      <p>
        Failed backend execution affected {notice.affected_samples} of {notice.total_samples} samples.
      </p>
      <ul>
        {notice.failures.map((item) => (
          <li key={JSON.stringify([item.sample_id, item.target, item.run_id])}>
            {item.sample_name} ({item.sample_id}) — {item.target} — {item.reference && item.reference + ' · '}
            {item.run_id} — {item.reason_codes.join(', ')}{' '}
            <button onClick={() => onQC(item.sample_id)}>QC · {item.sample_id}</button>
          </li>
        ))}
      </ul>
      <p>Valid results have been preserved. Review the QC and CRISPResso worksheets before interpretation.</p>
      <button onClick={() => onQC()}>Review affected samples in QC</button>
    </section>
  );
}
