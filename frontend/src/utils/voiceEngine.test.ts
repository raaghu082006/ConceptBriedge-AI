import assert from 'node:assert/strict';
import test from 'node:test';
import {
  chunkTextForSpeech,
  classifyMicrophoneError,
  findVoiceForLanguage,
  isSecureVoiceContext,
  LANGUAGE_OPTIONS,
  stripMarkdownForSpeech,
} from './voiceEngine.ts';

test('LANGUAGE_OPTIONS maps English, Hindi, and Kannada to exact Indian BCP-47 speech locales', () => {
  assert.equal(LANGUAGE_OPTIONS.english.bcp47, 'en-IN');
  assert.equal(LANGUAGE_OPTIONS.hindi.bcp47, 'hi-IN');
  assert.equal(LANGUAGE_OPTIONS.kannada.bcp47, 'kn-IN');
});

test('stripMarkdownForSpeech removes markdown syntax cleanly for TTS playback', () => {
  const input = '## Summary\n**Binary Search** runs in `O(log n)` time.';
  const cleaned = stripMarkdownForSpeech(input);
  assert.equal(cleaned, 'Summary Binary Search runs in O(log n) time.');
});

test('findVoiceForLanguage reports unavailable when browser speechSynthesis is absent', () => {
  const res = findVoiceForLanguage('kannada');
  assert.equal(res.available, false);
  assert.ok(res.reason && res.reason.length > 0);
});

test('classifyMicrophoneError gives clear site-settings guidance and secure origin defaults', () => {
  const denied = classifyMicrophoneError('NotAllowedError Permission denied');
  assert.equal(denied.state, 'denied');
  assert.match(denied.message, /Site settings/i);

  const missing = classifyMicrophoneError('NotFoundError Requested device not found');
  assert.equal(missing.state, 'unavailable');
  assert.match(missing.message, /microphone/i);

  assert.equal(isSecureVoiceContext(), true);
});

test('chunkTextForSpeech splits long Kannada explanations cleanly along sentence boundaries', () => {
  const sentence = 'ಕನ್ನಡ ವಿಜ್ಞಾನ ವಿವರಣೆ ಮತ್ತು ಸಂಕಲ್ಪನೆಗಳು ಬಹಳ ಮುಖ್ಯವಾಗಿವೆ. ';
  const longText = sentence.repeat(80);
  const chunks = chunkTextForSpeech(longText, 800);
  assert.ok(chunks.length > 1);
  assert.ok(chunks.every((c) => c.length <= 800));
});
