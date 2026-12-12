/** Exercise both fixed papers for the requested level in an isolated browser. */
import assert from 'node:assert/strict';
import {papers} from '../web/src/exam-content.ts';

export async function runLevel(page,level){
 const at=s=>page.locator(s),btn=name=>page.getByRole('button',{name,exact:true});
 const seen=[];
 for(const set of papers.filter(s=>s.level===level)){
  await at('.exam-config select').first().selectOption(level);
  await at('.exam-config select').last().selectOption(set.id);
  await page.getByRole('radio',{name:'Untimed'}).check();
  await btn('Start set').click();
  await at('[data-exam-running]').waitFor();
  assert.ok((await at('.exam-meta').innerText()).includes(set.id));
  for(const [n,q] of set.questions.entries()){
   await at('.exam-question .practice-word').filter({hasText:q.form}).waitFor();
   assert.equal(await at('.practice-word').innerText(),q.form);
   assert.equal(await at('.exam-map [aria-current]').count(),1);
   assert.equal(await at('.answer-copy,[data-exam-result],.feedback,.answer-grid [data-state]').count(),0);
   const choices=at('.answer-grid button');
   assert.equal(await choices.count(),4);
   const rendered=await choices.evaluateAll(nodes=>nodes.map(el=>el.lastChild.textContent));
   assert.deepEqual(rendered,q.choices);
   await choices.nth(q.choices.indexOf(q.reading)).click();
   await at('.answer-grid button[aria-pressed=true]').waitFor();
   if(n<9)await btn('Next question').click();
  }
  await btn('Submit set').click();await btn('Confirm submission').click();
  await at('[data-exam-result]').waitFor();
  assert.equal(await at('[data-count=correct]').innerText(),'10');
  assert.equal(await at('[data-count=incorrect]').innerText(),'0');
  assert.equal(await at('[data-count=unanswered]').innerText(),'0');
  assert.deepEqual(await at('[data-item-id]').evaluateAll(nodes=>nodes.map(el=>el.dataset.itemId)),set.questions.map(q=>q.id));
  for(const q of set.questions){
   const text=await at('[data-item-id="'+q.id+'"]').innerText();
   assert.ok(text.includes(q.reading)&&text.includes('JMdict #'+q.entryId+' · Sense '+q.sense));
  }
  assert.equal(await at('.exam-tools button').count(),1);
  seen.push({set:set.id,items:set.questions.length,correct:10,explanations:true});
  await btn('Back to sets').click();
 }
 assert.equal(seen.length,2);
 return seen;
}
