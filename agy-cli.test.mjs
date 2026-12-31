import test from 'node:test';
import assert from 'node:assert/strict';
import { parseAgyModelsOutput, parseAgyPrintOutput } from './agy-cli.mjs';

test('parseAgyModelsOutput parses real agy models table cleanly', () => {
  const sample = `Fetching available models...\ngemini-helium-medium\tGemini Helium (Medium)\nclaude-sonnet-5-5-medium\tClaude Sonnet 5.5 (Medium)\ngemini-pro-orchestrator\tOrchestrator (Carbon)\n`;
  const rows = parseAgyModelsOutput(sample);
  assert.equal(rows.length, 3);
  assert.deepEqual(rows[0], { id: 'gemini-helium-medium', label: 'Gemini Helium (Medium)', group: 'Gemini' });
  assert.deepEqual(rows[1], { id: 'claude-sonnet-5-5-medium', label: 'Claude Sonnet 5.5 (Medium)', group: 'Claude' });
  assert.equal(rows[2].group, 'Orchestrator');
});

test('parseAgyPrintOutput handles text, structured_output, and failure statuses', () => {
  const textOut = parseAgyPrintOutput(JSON.stringify({
    status: 'SUCCESS',
    response: 'Sẵn sàng.',
    usage: { input_tokens: 12, output_tokens: 4, cache_read_tokens: 0, total_tokens: 16 },
  }));
  assert.equal(textOut.text, 'Sẵn sàng.');
  assert.equal(textOut.usage.total, 16);

  const jsonOut = parseAgyPrintOutput(JSON.stringify({
    status: 'SUCCESS',
    structured_output: { ok: true, items: [1, 2] },
    usage: { input_tokens: 20, output_tokens: 10 },
  }));
  assert.deepEqual(JSON.parse(jsonOut.text), { ok: true, items: [1, 2] });

  assert.throws(() => parseAgyPrintOutput(JSON.stringify({ status: 'ERROR', error: 'quota exceeded' })), /quota exceeded/);
  assert.throws(() => parseAgyPrintOutput(''), /không trả về dữ liệu/);

  // NDJSON stream-json output
  const ndjson = [
    JSON.stringify({ event: 'init', conversation_id: 'abc' }),
    JSON.stringify({ event: 'step_update', step_update: { step_type: 'agent_response', text_delta: 'ok' } }),
    JSON.stringify({ event: 'result', result: { status: 'SUCCESS', structured_output: { variants: [1, 2, 3] }, usage: { input_tokens: 100, output_tokens: 50, total_tokens: 150 } } }),
  ].join('\n');
  const streamOut = parseAgyPrintOutput(ndjson);
  assert.deepEqual(JSON.parse(streamOut.text), { variants: [1, 2, 3] });
  assert.equal(streamOut.usage.total, 150);
});
