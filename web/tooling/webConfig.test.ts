// Закоммиченный config/web.yaml проходит схему; плохие значения и неизвестные ключи останавливают сборку (RULES §7.1).
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { ConfigError, loadWebConfig } from './webConfig';

// vitest запускается из web/ (npm test, CI)
const CONFIG = resolve(process.cwd(), '../config/web.yaml');
const SCHEMA = resolve(process.cwd(), 'config.schema.json');

describe('config/web.yaml', () => {
  it('passes its schema as committed', () => {
    const config = loadWebConfig(CONFIG, SCHEMA, {});
    expect(config.search).toMatchObject({ default_mode: 'hybrid', page_size: 10, vector_top_k: 50 });
  });

  it('takes WEB__SECTION__KEY from the environment with the schema type', () => {
    const config = loadWebConfig(CONFIG, SCHEMA, { WEB__SEARCH__PAGE_SIZE: '20', WEB__SUGGEST__ENABLED: 'false' });
    expect(config.search).toMatchObject({ page_size: 20 });
    expect(config.suggest).toMatchObject({ enabled: false });
  });

  it('rejects a value out of range and a key the file does not have', () => {
    expect(() => loadWebConfig(CONFIG, SCHEMA, { WEB__SEARCH__VECTOR_TOP_K: '500' })).toThrow(/vector_top_k.*above 50/);
    expect(() => loadWebConfig(CONFIG, SCHEMA, { WEB__SEARCH__COLOR: 'red' })).toThrow(ConfigError);
    expect(() => loadWebConfig(CONFIG, SCHEMA, { WEB__SEARCH__DEFAULT_MODE: 'knn' })).toThrow(/not one of/);
  });

  it('does not guess env values: 1 is not true, an empty or hex number is not an integer', () => {
    expect(() => loadWebConfig(CONFIG, SCHEMA, { WEB__SUGGEST__ENABLED: '1' })).toThrow(/true or false/);
    expect(() => loadWebConfig(CONFIG, SCHEMA, { WEB__HTTP__RETRY: '' })).toThrow(/integer/);
    expect(() => loadWebConfig(CONFIG, SCHEMA, { WEB__SEARCH__PAGE_SIZE: '0x10' })).toThrow(/integer/);
  });
});
