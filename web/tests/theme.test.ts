import test from 'node:test';
import assert from 'node:assert/strict';
import {parseTheme,effectiveTheme} from '../src/theme.ts';
test('theme settings are validated and system preference respected',()=>{
 assert.equal(parseTheme('dark'),'dark');assert.equal(parseTheme('light'),'light');
 assert.equal(parseTheme(null),'system');assert.equal(parseTheme('unknown'),'system');
 assert.equal(effectiveTheme('system',true),'dark');assert.equal(effectiveTheme('system',false),'light');
 assert.equal(effectiveTheme('light',true),'light');assert.equal(effectiveTheme('dark',false),'dark');
});
