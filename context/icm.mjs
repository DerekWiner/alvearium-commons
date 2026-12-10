import { setTimeout as wait } from 'node:timers/promises';
import { digest } from './provider.mjs';

const production = 'https://useicm.com';
const limit = 1024 * 1024;
const adapterVersion = '0.2.0';
const objectPattern = /^icm_[A-Za-z0-9_-]{3,64}$/;
const credentialPattern = /(?:icm_sk_|icm_live_|kicm_|wsk_|lcm_)[A-Za-z0-9_-]+/i;
const credentialAssignment = /\b(?:ICM_(?:OWNER_)?API_KEY\s*[:=]|Authorization\s*:\s*Bearer\s+)\s*["'`]?[A-Za-z0-9._~+/-]{12,}/i;

class IcmError extends Error {
  constructor(code, status) {
    super(status ? `ICM ${code} (HTTP ${status})` : `ICM ${code}`);
    this.code = code;
    this.status = status;
  }
}

async function responseText(response, binary = false) {
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body ?? []) {
    size += chunk.byteLength;
    if (size > limit) throw new IcmError('response_too_large');
    chunks.push(chunk);
  }
  const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: binary });
  return decoder.decode(Buffer.concat(chunks));
}

async function writeAcknowledgement(response) {
  const type = response.headers.get('content-type')?.split(';')[0].trim();
  let responseSchema = response.body ? 'unrecognised' : 'empty';
  try {
    if (type === 'application/json' && response.body) {
      const data = JSON.parse(await responseText(response));
      if (data?.ok === true && Number.isSafeInteger(data.version) && data.version >= 1 &&
          typeof data.updated_at === 'string' && Number.isFinite(Date.parse(data.updated_at))) {
        responseSchema = 'documented_llm_txt_update';
      } else if (data?.ok === true) {
        responseSchema = 'ok_without_full_metadata';
      }
    } else {
      await response.body?.cancel();
    }
  } catch {
    responseSchema = 'unreadable';
  }
  return { transportAcknowledgement: 'http_success', writeHttpStatus: response.status, responseSchema };
}

function comparePublication(approved, observed) {
  if (approved === observed) return 'byte_exact';
  if (approved.endsWith('\n') && !approved.endsWith('\r\n') &&
      approved.slice(0, -1) === observed) return 'equivalent_without_final_lf';
  return 'mismatch';
}

export class IcmProvider {
  #key;
  #origin;
  #objectId;
  #authObjectId;
  #fetch;
  #retryAfter = 0;

  constructor({ baseUrl = production, objectId, authObjectId = objectId, apiKey, fetchImpl = fetch }) {
    let url;
    try { url = new URL(baseUrl); } catch { throw new IcmError('invalid_base_url'); }
    if (url.protocol !== 'https:' || url.href !== url.origin + '/') {
      throw new IcmError('invalid_base_url');
    }
    if (apiKey && (url.origin !== production || !/^kicm_[A-Za-z0-9_-]+$/.test(apiKey))) {
      throw new IcmError('invalid_bot_credentials');
    }
    this.#origin = url.origin;
    this.#objectId = this.#validate(objectId);
    this.#authObjectId = this.#validate(authObjectId);
    this.#key = apiKey;
    this.#fetch = fetchImpl;
  }

  static fromEnv(env = process.env) {
    return new IcmProvider({
      baseUrl: env.ICM_BASE_URL, objectId: env.ICM_HASH, apiKey: env.ICM_API_KEY,
      authObjectId: env.ICM_AUTH_HASH,
    });
  }

  #validate(objectId) {
    if (typeof objectId !== 'string' || !objectPattern.test(objectId)) {
      throw new IcmError('invalid_object_id');
    }
    return objectId;
  }

  async #request(id, suffix = '', { authenticated = false, markdown } = {}) {
    const objectId = this.#validate(id);
    if (authenticated && (!this.#key || objectId !== this.#objectId)) {
      throw new IcmError('credentials_required_for_object');
    }
    const routeId = authenticated ? this.#authObjectId : objectId;
    const write = markdown !== undefined;
    const plain = !write && suffix === '/llm.txt';
    const headers = { Accept: plain ? 'text/plain' : 'application/json' };
    if (authenticated) headers.Authorization = `Bearer ${this.#key}`;
    if (write) headers['Content-Type'] = 'application/json';

    for (let attempt = 0; ; attempt++) {
      if (Date.now() < this.#retryAfter) throw new IcmError('rate_limited', 429);
      let response;
      try {
        response = await this.#fetch(`${this.#origin}/api/objects/${routeId}${suffix}`, {
          method: write ? 'PUT' : 'GET', headers, redirect: 'error', cache: 'no-store',
          signal: AbortSignal.timeout(4000),
          body: write ? JSON.stringify({ body: markdown }) : undefined,
        });
        if (response.ok) {
          if (write) return await writeAcknowledgement(response);
          const type = response.headers.get('content-type')?.split(';')[0].trim();
          if (type !== headers.Accept) throw new IcmError('unexpected_content_type');
          const body = await responseText(response, plain);
          if (this.#key && body.includes(this.#key)) throw new IcmError('credential_in_response');
          if (plain) return body;
          const value = JSON.parse(body);
          if (!value || typeof value !== 'object' || Array.isArray(value)) {
            throw new IcmError('invalid_response');
          }
          return value;
        }
        if (response.status === 429) {
          const header = response.headers.get('retry-after');
          const seconds = header && /^\d+$/.test(header) ? Number(header) : 60;
          this.#retryAfter = Math.max(this.#retryAfter, Date.now() + seconds * 1000);
        }
        await response.body?.cancel();
        if (write || attempt > 0 || ![502, 503, 504].includes(response.status)) {
          throw new IcmError('request_failed', response.status);
        }
      } catch (error) {
        if (error instanceof IcmError) throw error;
        if (write || attempt > 0 || (response && error instanceof SyntaxError)) {
          throw new IcmError('transport_or_response_failure');
        }
      }
      await wait(250);
    }
  }

  capabilities() {
    return {
      publicIdentity: true, publicMarkdown: true, localSnapshots: true,
      versions: 'bot_read', related: 'bot_read', publicWrite: 'bot_write_and_approval',
      credentialsConfigured: Boolean(this.#key), conditionalWrite: false,
    };
  }

  async resolve(objectId = this.#objectId) {
    const identity = await this.#request(objectId);
    if (identity.hash !== objectId) throw new IcmError('identity_mismatch');
    return {
      objectId, mailboxStatus: identity.mailbox_status === 'claimed' ? 'claimed' : 'unknown',
      trust: 'untrusted',
    };
  }

  async retrieve(objectId = this.#objectId) {
    const markdown = await this.#request(objectId, '/llm.txt');
    return {
      markdown, trust: 'untrusted',
      receipt: this.#receipt(objectId, digest(markdown), 'retrieve', 'ok', 'observed'),
    };
  }

  versions(objectId = this.#objectId, version) {
    if (version !== undefined && (!Number.isSafeInteger(version) || version < 1)) {
      throw new IcmError('invalid_version');
    }
    const query = version === undefined ? '' : `?version=${version}`;
    return this.#request(objectId, '/versions' + query, { authenticated: true });
  }

  related(objectId = this.#objectId) {
    return this.#request(objectId, '/icm-associations', { authenticated: true });
  }

  async checkReadAccess() {
    await this.#request(this.#objectId, '/context', { authenticated: true });
  }

  #receipt(objectId, contentDigest, operation, status, verification) {
    return {
      timestamp: new Date().toISOString(), objectId, contentDigest,
      provider: 'icm', adapterVersion, networkAccess: true,
      operation, status, verification,
    };
  }

  async publish({ objectId, markdown, approvedDigest, expectedDigest }) {
    if (objectId !== this.#objectId || !this.#key) throw new IcmError('write_not_configured');
    if (typeof markdown !== 'string' || !markdown.trim() ||
        !markdown.isWellFormed() || Buffer.byteLength(markdown) > limit ||
        credentialPattern.test(markdown) || credentialAssignment.test(markdown) ||
        markdown.includes(this.#key)) {
      throw new IcmError('invalid_public_markdown');
    }
    const contentDigest = digest(markdown);
    if (approvedDigest !== contentDigest || !/^[a-f0-9]{64}$/.test(expectedDigest)) {
      throw new IcmError('approval_required');
    }
    let acknowledgement = {
      transportAcknowledgement: 'not_attempted', writeHttpStatus: null, responseSchema: null,
    };
    const receipt = (status, verification, observedDigest = null) => ({
      timestamp: new Date().toISOString(), objectId, provider: 'icm', adapterVersion,
      networkAccess: true, operation: 'publish', status, verification,
      approvedDigest: contentDigest, observedDigest,
      semanticEquivalent: ['byte_exact', 'equivalent_without_final_lf'].includes(verification),
      ...acknowledgement,
      writeObjectId: this.#authObjectId,
    });
    const before = await this.retrieve(objectId);
    if (before.receipt.contentDigest !== expectedDigest) {
      return receipt('conflict', 'not_attempted', before.receipt.contentDigest);
    }
    if (this.#authObjectId !== objectId) {
      const writeTarget = await this.retrieve(this.#authObjectId);
      if (writeTarget.receipt.contentDigest !== expectedDigest) {
        return receipt('conflict', 'not_attempted');
      }
    }
    const beforeComparison = comparePublication(markdown, before.markdown);
    if (beforeComparison !== 'mismatch') {
      return receipt('unchanged', beforeComparison, before.receipt.contentDigest);
    }
    try {
      acknowledgement = await this.#request(objectId, '/llm.txt', { markdown, authenticated: true });
    } catch (error) {
      const rejected = error.status >= 400 && error.status < 500;
      const transportAcknowledgement = error.status ? 'http_error' : 'indeterminate';
      acknowledgement = {
        transportAcknowledgement, writeHttpStatus: error.status ?? null, responseSchema: null,
      };
      if (rejected) return receipt('rejected', 'not_attempted');
    }
    const status = acknowledgement.transportAcknowledgement === 'http_success' ? 'accepted' : 'indeterminate';
    try {
      const after = await this.retrieve(objectId);
      return receipt(status, comparePublication(markdown, after.markdown), after.receipt.contentDigest);
    } catch {
      return receipt(status, 'unavailable');
    }
  }
}
