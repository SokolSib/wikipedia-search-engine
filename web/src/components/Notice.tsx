import { IconAlertTriangle, IconInfoCircle, IconRefresh } from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { strings } from '../strings';
import styles from './Notice.module.css';

interface Props {
  tone: 'info' | 'error';
  children: ReactNode;
  onRetry?: () => void;
}

export function Notice({ tone, children, onRetry }: Props) {
  const Icon = tone === 'error' ? IconAlertTriangle : IconInfoCircle;
  return (
    <div className={styles.notice} data-tone={tone} role={tone === 'error' ? 'alert' : 'status'}>
      <Icon size={20} aria-hidden="true" className={styles.icon} />
      <div className={styles.text}>{children}</div>
      {onRetry && (
        <button type="button" className={styles.retry} onClick={onRetry}>
          <IconRefresh size={16} aria-hidden="true" />
          {strings.errors.retry}
        </button>
      )}
    </div>
  );
}
