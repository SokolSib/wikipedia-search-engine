// Light / dark / system: toggle buttons (aria-pressed) in a labelled group, like the mode tabs; Tab moves between them.
import { IconDeviceDesktop, IconMoon, IconSun } from '@tabler/icons-react';
import { useTheme, type Theme } from '../hooks/useTheme';
import { strings } from '../strings';
import styles from './ThemeSwitch.module.css';

const OPTIONS: { theme: Theme; Icon: typeof IconSun }[] = [
  { theme: 'light', Icon: IconSun },
  { theme: 'dark', Icon: IconMoon },
  { theme: 'system', Icon: IconDeviceDesktop },
];

export function ThemeSwitch() {
  const [theme, setTheme] = useTheme();
  return (
    <div className={styles.switch} role="group" aria-label={strings.theme.label}>
      {OPTIONS.map(({ theme: option, Icon }) => (
        <button
          key={option}
          type="button"
          aria-pressed={theme === option}
          title={strings.theme[option]}
          aria-label={strings.theme[option]}
          className={styles.option}
          onClick={() => setTheme(option)}
        >
          <Icon size={16} stroke={1.75} aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}
