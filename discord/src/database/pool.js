import pg from 'pg';
import { env } from '../config/env.js';
import { buildPoolSsl } from './ssl.js';

const { Pool } = pg;

const pool = new Pool({
  connectionString: env.database.url,
  max: 10,
  ssl: buildPoolSsl({ mode: env.database.sslMode, caFile: env.database.sslCaFile }),
});

export async function closePool() {
  await pool.end();
}

export { pool };
