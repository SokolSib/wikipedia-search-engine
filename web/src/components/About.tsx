import { SEARCH_MODES } from '../domain/modes';
import { strings } from '../strings';
import styles from './About.module.css';
import { MODE_ICONS } from './modeIcons';

export function About() {
  return (
    <section id="about" className={styles.about} aria-labelledby="about-title">
      <h2 id="about-title" className={styles.title}>
        {strings.about.title}
      </h2>
      <div className={styles.cards}>
        {strings.about.items.map(([name, text], index) => {
          const Icon = MODE_ICONS[SEARCH_MODES[index] ?? 'bm25'];
          return (
            <article key={name} className={styles.card}>
              <h3>
                <Icon size={18} aria-hidden="true" />
                {name}
              </h3>
              <p>{text}</p>
            </article>
          );
        })}
      </div>
      <p className={styles.note}>{strings.about.note}</p>
    </section>
  );
}
