import {existsSync} from 'node:fs';
import path from 'node:path';
import {loadEnvFile} from 'node:process';

// Shared by the interactive app and scheduled entry points. Explicit process
// variables retain precedence, as with Node's standard dotenv loader.
export function loadDatabaseEnv(root = process.cwd()) {
  const file = path.join(root, '.env.database');
  if (existsSync(file)) loadEnvFile(file);
}
