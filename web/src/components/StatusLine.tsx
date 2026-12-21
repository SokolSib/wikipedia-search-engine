import type { Availability } from '../hooks/useReadiness';
import { strings } from '../strings';
import styles from './StatusLine.module.css';

export function StatusLine({ availability }: { availability: Availability }) {
  return (
    <p className={styles.status} data-state={availability} role="status">
      <span className={styles.dot} aria-hidden="true" />
      {strings.status[availability]}
    </p>
  );
}
