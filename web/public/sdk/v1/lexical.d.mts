import type {Snapshot,Query,Lookup,Entry,Pair} from './client.mjs';
export const LEXICAL_VERSION:string;
export type OccurrenceContext={project:'it-daily'|'n1';scope:string;date:string;id:string;example:string};
export type LookupContext={readingRole?:'lemma'|'surface';surfaceForm?:string;occurrence?:OccurrenceContext};
export type ContextReview={selectedId:number;expectedIds:number[];reason:string;source:{schema:number;snapshot:string;itCommit:string;n1Commit:string;reviewDate:string};occurrence:OccurrenceContext;supportedPairs:(Pair&{supportSenseIds:number[]})[];disposition:string};
export type ReadingEvidence={originalReading:string;lemmaReading:string;surfaceReading:string|null;surfaceForm:string|null;readingRole:'lemma'|'surface';dictionaryReading:string};
export type LexicalCandidate=Pair&{readingEvidence?:ReadingEvidence;id:number;relation:string;requiredPos:string[];supportSenseIds:number[];pos:string[]};
export type Extension={id:string;auditId:string;word:string;reading:string;lemmaReading:string;kind:string;note:string;excludedIds:number[];source:{schema:number;snapshot:string;audit:string;license:string};components:{form:string;reading:string;expectedIds:number[];candidates:LexicalCandidate[];verified:boolean}[];verified:boolean};
export type LexicalResolution={original:Required<Query>;exact:Lookup;status:'exact'|'ambiguous'|'context-candidate'|'morphology'|'morphology-ambiguous'|'reading-adapted'|'reading-ambiguous'|'extension'|'extension-review'|'missing';candidates:LexicalCandidate[];extension?:Extension;reviewed?:ContextReview};
export function applicableSenses(entry:Entry,pair:Pair,required?:string[]):Entry['senses'];
export function candidatesFor(snapshot:Snapshot,form:string,reading:string,required:string[],relation:string):Promise<LexicalCandidate[]>;
export function strictMorphology(snapshot:Snapshot,query:Query):Promise<LexicalCandidate[]>;
export function readingCandidates(snapshot:Snapshot,query:Query,context?:LookupContext):Promise<LexicalCandidate[]>;
export function resolveLexical(snapshot:Snapshot,query:Query,context?:LookupContext):Promise<LexicalResolution>;

export function lookupExtension(snapshot:Snapshot,query:Query):Promise<Extension|null>;

export function reviewAmbiguity(snapshot:Snapshot,query:Query,exact:Lookup,occurrence?:OccurrenceContext):Promise<ContextReview|null>;
