// Icon set A (owner's choice): words, an idea, two streams joined, columns side by side.
import { IconAbc, IconArrowsJoin, IconBulb, IconColumns3 } from '@tabler/icons-react';
import type { ViewMode } from '../domain/modes';

export const MODE_ICONS: Record<ViewMode, typeof IconAbc> = {
  bm25: IconAbc,
  semantic: IconBulb,
  hybrid: IconArrowsJoin,
  compare: IconColumns3,
};
