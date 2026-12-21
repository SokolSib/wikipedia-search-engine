// Конфигурация UI на этапе сборки: config/web.yaml, проверенный по config.schema.json, затем env WEB__SECTION__KEY.
// Та же модель, что у Python-сервисов (RULES §7.1): каждый ключ есть в файле, плохое значение останавливает сборку.
import { readFileSync } from 'node:fs';
import { parse } from 'yaml';

type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

interface Schema {
  type?: 'object' | 'string' | 'integer' | 'boolean';
  properties?: Record<string, Schema>;
  required?: string[];
  additionalProperties?: boolean;
  enum?: string[];
  minimum?: number;
  maximum?: number;
  pattern?: string;
}

export class ConfigError extends Error {}

/** Проверяет подмножество JSON Schema, используемое config.schema.json; ошибки называют файл и ключ. */
export function validate(value: Json | undefined, schema: Schema, path: string, file: string): void {
  const where = `${file}: ${path || '(root)'}`;
  switch (schema.type) {
    case 'object': {
      if (typeof value !== 'object' || value === null || Array.isArray(value)) {
        throw new ConfigError(`${where}: expected a section`);
      }
      const props = schema.properties ?? {};
      for (const key of schema.required ?? []) {
        if (!(key in value)) throw new ConfigError(`${where}: missing key ${key}`);
      }
      if (schema.additionalProperties === false) {
        const unknown = Object.keys(value).filter((key) => !(key in props));
        if (unknown.length) throw new ConfigError(`${where}: unknown key(s) ${unknown.join(', ')}`);
      }
      for (const [key, child] of Object.entries(props)) {
        validate(value[key], child, path ? `${path}.${key}` : key, file);
      }
      return;
    }
    case 'integer':
      if (typeof value !== 'number' || !Number.isInteger(value)) throw new ConfigError(`${where}: expected an integer`);
      if (schema.minimum !== undefined && value < schema.minimum) {
        throw new ConfigError(`${where}: ${value} is below ${schema.minimum}`);
      }
      if (schema.maximum !== undefined && value > schema.maximum) {
        throw new ConfigError(`${where}: ${value} is above ${schema.maximum}`);
      }
      return;
    case 'boolean':
      if (typeof value !== 'boolean') throw new ConfigError(`${where}: expected true or false`);
      return;
    case 'string':
      if (typeof value !== 'string') throw new ConfigError(`${where}: expected a string`);
      if (schema.enum && !schema.enum.includes(value)) {
        throw new ConfigError(`${where}: ${value} is not one of ${schema.enum.join(', ')}`);
      }
      if (schema.pattern && !new RegExp(schema.pattern).test(value)) {
        throw new ConfigError(`${where}: ${value} does not match ${schema.pattern}`);
      }
      return;
    default:
      throw new ConfigError(`${where}: unsupported schema type ${String(schema.type)}`);
  }
}

function envValue(name: string, raw: string, type: Schema['type']): Json {
  if (type === 'integer') {
    if (!/^-?\d+$/u.test(raw)) throw new ConfigError(`env ${name}: expected an integer, got "${raw}"`);
    return Number(raw);
  }
  if (type === 'boolean') {
    if (raw !== 'true' && raw !== 'false') throw new ConfigError(`env ${name}: expected true or false, got "${raw}"`);
    return raw === 'true';
  }
  return raw;
}

/** Применяет переменные WEB__SECTION__KEY, приводя текст к типу, который объявляет схема. */
export function applyEnv(config: Record<string, Json>, schema: Schema, env: Record<string, string | undefined>) {
  for (const [name, raw] of Object.entries(env)) {
    const match = /^WEB__([A-Z0-9]+(?:_[A-Z0-9]+)*)__([A-Z0-9]+(?:_[A-Z0-9]+)*)$/.exec(name);
    if (!match?.[1] || !match[2] || raw === undefined) continue;
    const [section, key] = [match[1].toLowerCase(), match[2].toLowerCase()];
    const type = schema.properties?.[section]?.properties?.[key]?.type;
    if (!type) throw new ConfigError(`env ${name}: no key ${section}.${key} in config/web.yaml`);
    const target = config[section];
    if (typeof target !== 'object' || target === null || Array.isArray(target)) continue;
    target[key] = envValue(name, raw, type);
  }
}

export function loadWebConfig(
  configFile: string,
  schemaFile: string,
  env: Record<string, string | undefined> = process.env,
): Record<string, Json> {
  const schema = JSON.parse(readFileSync(schemaFile, 'utf-8')) as Schema;
  const config = parse(readFileSync(configFile, 'utf-8')) as Record<string, Json>;
  applyEnv(config, schema, env);
  validate(config, schema, '', 'config/web.yaml');
  return config;
}
