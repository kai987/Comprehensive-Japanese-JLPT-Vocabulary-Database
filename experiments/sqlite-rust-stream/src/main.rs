use rusqlite::{Connection,params_from_iter,types::Value};
use std::{error::Error,fs::File,io::{self,BufReader,Read},path::Path,time::Instant};
const TABLES:[&str;10]=["metadata","entity_codes","entries","forms","readings","search_pairs","senses","glosses","xrefs","annotations"];
const WIDTHS:[usize;10]=[2,2,2,3,4,5,2,6,10,6];
fn byte(r:&mut impl Read)->Result<u8,Box<dyn Error>> {let mut b=[0u8;1];r.read_exact(&mut b)?;Ok(b[0])}
fn value(r:&mut impl Read)->Result<Value,Box<dyn Error>>{
 match byte(r)? {
  0=>Ok(Value::Null),
  1=>{let mut b=[0;8];r.read_exact(&mut b)?;Ok(Value::Integer(i64::from_le_bytes(b)))},
  2=>{let mut b=[0;4];r.read_exact(&mut b)?;let n=u32::from_le_bytes(b) as usize;
   if n>64*1024*1024{return Err("oversize field".into())}
   let mut data=vec![0;n];r.read_exact(&mut data)?;Ok(Value::Text(String::from_utf8(data)?))},
  _=>Err("invalid value tag".into())
 }
}
fn main()->Result<(),Box<dyn Error>> {
 let args:Vec<_>=std::env::args().collect();if args.len()!=4{return Err("usage: writer rows.bin output.sqlite sql_dir".into())}
 let start=Instant::now();
 let sql_dir=Path::new(&args[3]);
 let db=Connection::open(&args[2])?;
 db.execute_batch(&std::fs::read_to_string(sql_dir.join("schema.sql"))?)?;
 db.execute_batch("PRAGMA synchronous=OFF; BEGIN;")?;
 let t=Instant::now();let mut rows=0u64;
 {
  let mut statements=Vec::new();
  for (table,n) in TABLES.iter().zip(WIDTHS) {
   let sql=format!("INSERT INTO {} VALUES({})",table,vec!["?";n].join(","));
   statements.push(db.prepare(&sql)?);
  }
  let reader:Box<dyn Read>=if args[1]=="-" {Box::new(io::stdin())} else {Box::new(File::open(&args[1])?)};
  let mut input=BufReader::with_capacity(1024*1024,reader);
  let mut tag=[0;1];let mut values=Vec::with_capacity(10);
  loop{
   if input.read(&mut tag)?==0{return Err("missing end-of-stream marker".into())}
   if tag[0]==255 {if input.read(&mut tag)?!=0{return Err("trailing data".into())} break}
   let i=tag[0] as usize;if i>=TABLES.len(){return Err("invalid table tag".into())}
   values.clear();
   for _ in 0..WIDTHS[i]{values.push(value(&mut input)?)}
   statements[i].execute(params_from_iter(values.iter()))?;rows+=1;
  }
 }
 db.execute_batch("COMMIT;")?;
 let insert=t.elapsed().as_secs_f64();
 let t=Instant::now();db.execute_batch(&std::fs::read_to_string(sql_dir.join("indexes.sql"))?)?;
 let index=t.elapsed().as_secs_f64();
 let t=Instant::now();
 for table in TABLES.iter().skip(1) {
  let _:i64=db.query_row(&format!("SELECT count(*) FROM {table}"),[],|r|r.get(0))?;
 }
 let mut foreign=db.prepare("PRAGMA foreign_key_check")?;
 if foreign.query([])?.next()?.is_some(){return Err("foreign key check failed".into())}
 let integrity:String=db.query_row("PRAGMA integrity_check",[],|r|r.get(0))?;
 if integrity!="ok"{return Err("integrity check failed".into())}
 let check=t.elapsed().as_secs_f64();
 let source_id:String=db.query_row("SELECT sqlite_source_id()",[],|r|r.get(0))?;
 drop(foreign);db.close().map_err(|(_,e)|e)?;
 let rss=std::fs::read_to_string("/proc/self/status")?.lines().find(|l|l.starts_with("VmHWM:")).and_then(|l|l.split_whitespace().nth(1)).and_then(|s|s.parse::<f64>().ok()).ok_or("missing VmHWM")?/1024.;
 println!("{{\"rows\":{},\"writer_seconds\":{:.3},\"peak_rss_mib\":{:.3},\"insert_decode_commit_seconds\":{:.3},\"index_seconds\":{:.3},\"count_integrity_seconds\":{:.3},\"sqlite_source_id\":\"{}\"}}",rows,start.elapsed().as_secs_f64(),rss,insert,index,check,source_id);
 Ok(())
}
