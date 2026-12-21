// Заглавное изображение статьи из Википедии (D-go6-14 A); плитка с первой буквой, если его нет или оно не загрузилось.
import { useState } from 'react';
import { initialOf } from '../domain/articles';
import styles from './Thumbnail.module.css';

export function Thumbnail({ title, src }: { title: string; src: string | undefined }) {
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src) {
    return (
      <span className={styles.tile} aria-hidden="true">
        {initialOf(title)}
      </span>
    );
  }
  return (
    <img
      className={styles.image}
      src={src}
      alt=""
      width={48}
      height={48}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(src)}
    />
  );
}
