import assert from 'node:assert/strict';
import test from 'node:test';

import { approvedAttachmentUrl } from '../src/security/attachmentManifest.js';

const attachmentId = 'a'.repeat(32);
const coreUrl = 'https://api.example.test';

test('accepts a Core-issued local evidence manifest', () => {
  assert.equal(
    approvedAttachmentUrl(
      {
        attachment_id: attachmentId,
        delivery_url: `/api/v2/uploads/2026/09/${attachmentId}.webp?expires=1&sig=abc`,
      },
      coreUrl,
    ),
    `https://api.example.test/api/v2/uploads/2026/09/${attachmentId}.webp?expires=1&sig=abc`,
  );
});

test('rejects model URL, local path, and malformed evidence IDs', () => {
  assert.equal(approvedAttachmentUrl('https://attacker.test/x.webp', coreUrl), null);
  assert.equal(
    approvedAttachmentUrl(
      { attachment_id: attachmentId, delivery_url: 'https://attacker.test/x.webp' },
      coreUrl,
    ),
    null,
  );
  assert.equal(
    approvedAttachmentUrl(
      { attachment_id: attachmentId, delivery_url: '../../secrets.txt' },
      coreUrl,
    ),
    null,
  );
  assert.equal(
    approvedAttachmentUrl(
      { attachment_id: 'untrusted', delivery_url: `/api/v2/uploads/${attachmentId}.webp?expires=1&sig=abc` },
      coreUrl,
    ),
    null,
  );
});

test('rejects the retired public path and unsigned or padded query strings', () => {
  for (const deliveryUrl of [
    `/static/uploads/2026/09/${attachmentId}.webp`,
    `/api/v2/uploads/2026/09/${attachmentId}.webp`,
    `/api/v2/uploads/2026/09/${attachmentId}.webp?expires=1&sig=abc&x=1`,
  ]) {
    assert.equal(
      approvedAttachmentUrl({ attachment_id: attachmentId, delivery_url: deliveryUrl }, coreUrl),
      null,
    );
  }
});
