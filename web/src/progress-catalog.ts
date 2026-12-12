import type {Manifest} from './catalog.ts';
import type {Course} from './learning-path.ts';
import {verifiedCourses} from './progress-format.ts';
import profiles from './progress-courses.json' with {type:'json'};

let bundled:Promise<Course[]>|undefined;
// Course descriptions are public. No record, import, or preference is used
// to construct a network request, even when a single offline level is open.
export async function currentCourses(meta:Manifest,current?:Course){
 const list=meta.mode==='public'?(await (bundled??=verifiedCourses(profiles))).filter(c=>c.snapshot===meta.snapshot):[];
 if(!current)return list;
 return [...list.filter(c=>c.level!==current.level),current];
}
