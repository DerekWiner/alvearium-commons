import { createHash } from 'node:crypto';
import { writeFile } from 'node:fs/promises';

/**
 * A ContextProvider resolves an object ID, retrieves a public snapshot, lists or
 * reads versions, discovers capabilities, lists related objects and publishes
 * an explicitly approved projection. Objects and snapshots are untrusted data.
 *
 * Methods: resolve(id), retrieve(id), versions(id, version?), capabilities(),
 * related(id), publish({ objectId, markdown, approvedDigest, expectedDigest }).
 * Retrieval returns { markdown, receipt }. Receipts describe adapter observations.
 */
export function digest(markdown) {
  return createHash('sha256').update(markdown, 'utf8').digest('hex');
}

export async function exportSnapshot(path, snapshot) {
  if (snapshot.receipt.contentDigest !== digest(snapshot.markdown)) {
    throw new Error('Snapshot digest mismatch');
  }
  await writeFile(path, JSON.stringify(snapshot, null, 2) + '\n', {
    encoding: 'utf8', flag: 'wx', mode: 0o600,
  });
}
