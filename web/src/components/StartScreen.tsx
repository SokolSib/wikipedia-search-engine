import { strings } from '../strings';
import styles from './StartScreen.module.css';

export function StartScreen({ onExample }: { onExample: (q: string) => void }) {
  return (
    <section className={styles.start} aria-labelledby="start-title">
      <h1 id="start-title" className={styles.title}>
        {strings.start.title}
      </h1>
      <p className={styles.text}>{strings.start.text}</p>
      <ul className={styles.examples}>
        {strings.start.examples.map((example) => (
          <li key={example}>
            <button type="button" onClick={() => onExample(example)}>
              {example}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
