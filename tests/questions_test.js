// Whose question is it, and who can be asked (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* questions-logic:start[^\n]*\*\/([\s\S]*?)\/\* questions-logic:end \*\//);
assert.ok(m, 'questions-logic markers not found in templates/index.html');
const {qSame, qAttention, qNames} = new Function(m[1] + '; return {qSame, qAttention, qNames};')();

const late = {key: 'late'}, due = {key: 'due:1'};
const q = (key, asked_to, asked_by, answered_at = null) => ({key, question: {asked_to, asked_by, answered_at}});
const items = [due, q('forSam', 'Sam', 'Dana'), q('forDana', 'Dana', 'Priya'), q('answered', 'Priya', 'Dana', '2026-12-29 10:00:00'), late];
const keys = (me) => qAttention(items, me).map(i => i.key + (i.mine ? '*' : ''));

test('what is for me goes on top, and everyone sees the open ones', () => {
  assert.deepStrictEqual(keys('Sam'), ['forSam*', 'due:1', 'forDana', 'late']);
});
test('an answer shows only to the person who asked', () => {
  assert.deepStrictEqual(keys(' dana '), ['forDana*', 'answered*', 'due:1', 'forSam', 'late']);
  assert.deepStrictEqual(keys('Priya'), ['due:1', 'forSam', 'forDana', 'late']);
});
test('a PC with no name puts every open question on top', () => {
  assert.deepStrictEqual(keys(''), ['forSam', 'forDana', 'due:1', 'late']);
});
test('names match whatever the case and spaces, also with accents, and blank matches nobody', () => {
  assert.ok(qSame('José  Ruiz', ' josé ruiz')); assert.ok(!qSame('', '')); assert.ok(!qSame('Sam', 'Sam B'));
});
test('names to ask: encoders first, each once, without mine', () => {
  assert.deepStrictEqual(qNames(['Sam', 'Priya', ''], ['priya', 'Dana', 'Nima'], 'dana'), ['Sam', 'Priya', 'Nima']);
});
