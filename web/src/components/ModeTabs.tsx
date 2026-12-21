import { VIEW_MODES, type ViewMode } from '../domain/modes';
import { strings } from '../strings';
import { MODE_ICONS } from './modeIcons';
import styles from './ModeTabs.module.css';

export function ModeTabs({ mode, onChange }: { mode: ViewMode; onChange: (mode: ViewMode) => void }) {
  return (
    <nav className={styles.tabs} aria-label="Режим поиска">
      {VIEW_MODES.map((option) => {
        const Icon = MODE_ICONS[option];
        return (
          <button
            key={option}
            type="button"
            className={styles.tab}
            aria-pressed={mode === option}
            title={strings.modeHints[option]}
            onClick={() => onChange(option)}
          >
            <Icon size={17} stroke={1.8} aria-hidden="true" />
            {strings.modes[option]}
          </button>
        );
      })}
    </nav>
  );
}
