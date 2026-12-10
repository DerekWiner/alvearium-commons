import { readFile } from 'node:fs/promises';
import { IcmProvider } from './icm.mjs';
import { exportSnapshot } from './provider.mjs';

try {
  const [command, path, expectedDigest, approvedDigest] = process.argv.slice(2);
  const objectId = process.env.ICM_HASH;
  const provider = IcmProvider.fromEnv();
  if (command === 'smoke' || command === 'snapshot') {
    const identity = await provider.resolve();
    const snapshot = await provider.retrieve();
    if (command === 'snapshot') await exportSnapshot(path, snapshot);
    let authenticatedRead = 'not_configured';
    if (command === 'smoke' && provider.capabilities().credentialsConfigured) {
      await provider.checkReadAccess();
      authenticatedRead = 'ok';
    }
    console.log(JSON.stringify({ identity, ...snapshot.receipt, authenticatedRead }));
  } else if (command === 'publish' && path && expectedDigest && approvedDigest) {
    const handle = await readFile(path);
    const markdown = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(handle);
    const receipt = await provider.publish({ objectId, markdown, expectedDigest, approvedDigest });
    console.log(JSON.stringify(receipt));
    if (!['accepted', 'unchanged'].includes(receipt.status) || receipt.verification !== 'matched') {
      process.exitCode = 1;
    }
  } else {
    throw new Error('Invalid command');
  }
} catch (error) {
  const status = Number.isInteger(error.status) ? error.status : undefined;
  console.error(JSON.stringify({ status: 'failed', httpStatus: status }));
  process.exitCode = 1;
}
