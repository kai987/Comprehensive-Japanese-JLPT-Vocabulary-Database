import type {Snapshot,Query,Lookup,Entry,Pair} from './client.mjs';
export const LEXICAL_VERSION:string;
export type LexicalCandidate=Pair&{id:number;relation:string;requiredPos:string[];supportSenseIds:number[];pos:string[]};
export type LexicalResolution={original:Required<Query>;exact:Lookup;status:'exact'|'ambiguous'|'morphology'|'morphology-ambiguous'|'missing';candidates:LexicalCandidate[]};
export function applicableSenses(entry:Entry,pair:Pair,required?:string[]):Entry['senses'];
export function candidatesFor(snapshot:Snapshot,form:string,reading:string,required:string[],relation:string):Promise<LexicalCandidate[]>;
export function strictMorphology(snapshot:Snapshot,query:Query):Promise<LexicalCandidate[]>;
export function resolveLexical(snapshot:Snapshot,query:Query):Promise<LexicalResolution>;
