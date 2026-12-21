// Набор иконок A (выбор владельца): слова, идея, два слитых потока, колонки рядом.
import { IconAbc, IconArrowsJoin, IconBulb, IconColumns3 } from '@tabler/icons-react';
import type { ViewMode } from '../domain/modes';

export const MODE_ICONS: Record<ViewMode, typeof IconAbc> = {
  bm25: IconAbc,
  semantic: IconBulb,
  hybrid: IconArrowsJoin,
  compare: IconColumns3,
};
