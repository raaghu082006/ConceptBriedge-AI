import assert from 'node:assert/strict';
import test from 'node:test';
import {
  deriveDisplayNameFromEmail,
  getKnowledgeNodePalette,
  getSubjectVisualTheme,
  getTimeOfDayGreeting,
} from './uiPreferences.ts';

test('deriveDisplayNameFromEmail formats typical academic and personal emails cleanly', () => {
  assert.equal(deriveDisplayNameFromEmail('alex.chen@university.edu'), 'Alex Chen');
  assert.equal(deriveDisplayNameFromEmail('priya_sharma22@gmail.com'), 'Priya Sharma');
  assert.equal(deriveDisplayNameFromEmail('1234@example.com'), 'Learner');
});

test('getTimeOfDayGreeting formats morning, afternoon, and evening greetings', () => {
  assert.equal(
    getTimeOfDayGreeting('Maya', new Date(2026, 5, 1, 9, 15)),
    'Good morning, Maya'
  );
  assert.equal(
    getTimeOfDayGreeting('Maya', new Date(2026, 5, 1, 14, 0)),
    'Good afternoon, Maya'
  );
  assert.equal(
    getTimeOfDayGreeting('Maya', new Date(2026, 5, 1, 20, 30)),
    'Good evening, Maya'
  );
});

test('getSubjectVisualTheme maps academic streams to distinct visual motifs', () => {
  assert.equal(getSubjectVisualTheme('Linear Algebra', 'Science').motif, 'math');
  assert.equal(getSubjectVisualTheme('Quantum Mechanics', 'Science').motif, 'physics');
  assert.equal(getSubjectVisualTheme('Cell Biology', 'Science').motif, 'biology');
  assert.equal(getSubjectVisualTheme('Organic Chemistry', 'Science').motif, 'chemistry');
  assert.equal(
    getSubjectVisualTheme('Database Management Systems', 'Engineering and Technology').motif,
    'computing'
  );
  assert.equal(getSubjectVisualTheme('Macroeconomics', 'Commerce and Business').motif, 'commerce');
  assert.equal(getSubjectVisualTheme('Modern History', 'Arts and Humanities').motif, 'humanities');
});

test('getKnowledgeNodePalette maps node states to Green, Blue, Orange, Red, and Grey consistently', () => {
  assert.equal(getKnowledgeNodePalette('needs_revision', true, 40).hex, '#EF4444');
  assert.equal(getKnowledgeNodePalette('needs_revision', false, 52).hex, '#F59E0B');
  assert.equal(getKnowledgeNodePalette('mastered', false, 88).hex, '#10B981');
  assert.equal(getKnowledgeNodePalette('in_progress', false, 60).hex, '#38BDF8');
  assert.equal(getKnowledgeNodePalette('not_started', false, 0).hex, '#94A3B8');
});
