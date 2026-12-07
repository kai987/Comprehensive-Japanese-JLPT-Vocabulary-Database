export const SDK_VERSION:string;
export const DEFAULT_BASE:string;
export class VocabularyError extends Error {code:string;constructor(code:string,message:string)}
export type Pair={form:string;reading:string};
export type Query={word:string;reading?:string};
export type Candidate=Pair&{id:number;level:string|null;pairs:Pair[]};
export type Metadata={mode:'public';snapshot:string;version:string;created:string;entries:number;sources:string[];credits:Record<string,string>;license:string;[key:string]:unknown};
export type Entry={id:number;forms:string[];readings:string[];pairs:Pair[];senses:{id:number;pos:string[];glosses:{lang:string;text:string;kind?:string|null}[];restrictions:{type:string;value:string}[];notes:string[]}[];translations?:{master_sense:number;glosses:{text:string}[];review_status:string}[];examples?:{sense:number;source_type:string;source_id:string;ja:string;en:string;target:string}[];notes?:{source_table:string;source_key:string;data:unknown;review_status:string}[];levels?:{source:string;level:string}[]};
export type Lookup={status:'missing'|'matched'|'ambiguous';query:Required<Query>;snapshot:string;version:string;candidates:Candidate[]};
export type Reference={schema:1;key:string;ent_seq:number;form:string;reading:string;snapshot:string;version:string;fingerprint:string};
export type Snapshot={metadata:Readonly<Metadata>;getEntry(id:number):Promise<Entry|null>;lookup(query:Query):Promise<Lookup>;lookupMany(queries:Query[]):Promise<Lookup[]>;search(query:Query,limit?:number):Promise<Candidate[]>;makeReference(id:number,form:string,reading:string):Promise<Reference>};
export function normalize(value:string):string;
export function referenceKey(id:number,form:string,reading:string):string;
export function dictionaryLink(options?:{word?:string;reading?:string;entryId?:number;review?:boolean}):string;
export function createVocabularyClient(options?:{baseUrl?:string;fetchImpl?:typeof fetch;timeoutMs?:number;cacheEntries?:number}):{openSnapshot():Promise<Snapshot>};
