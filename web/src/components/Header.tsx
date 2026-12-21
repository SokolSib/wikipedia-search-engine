import { REPOSITORY_URL } from '../config';
import { strings } from '../strings';
import styles from './Header.module.css';
import { Logo } from './Logo';
import { ThemeSwitch } from './ThemeSwitch';

export function Header({ onHome }: { onHome: () => void }) {
  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <a
          className={styles.brand}
          href="/"
          onClick={(event) => {
            event.preventDefault();
            onHome();
          }}
        >
          <Logo />
          <span>
            <span className={styles.name}>{strings.appName}</span>
            <span className={styles.tagline}>{strings.tagline}</span>
          </span>
        </a>
        <nav className={styles.nav} aria-label="Ссылки">
          <a href="#about">{strings.nav.about}</a>
          <a href={`${REPOSITORY_URL}/tree/main/services/search_api#readme`} target="_blank" rel="noreferrer">
            {strings.nav.api}
          </a>
          <a href={REPOSITORY_URL} target="_blank" rel="noreferrer">
            {strings.nav.github}
          </a>
          <ThemeSwitch />
        </nav>
      </div>
    </header>
  );
}
