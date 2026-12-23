// Writes library/unicode.vva from the toolchain's own Unicode tables.
// Usage: rustc -O tools/unicode-tables.rs -o target/unicode-tables && target/unicode-tables > library/unicode.vva
type R=Vec<(u32,u32,u32)>;
fn all()->impl Iterator<Item=char>{(128u32..0x110000).filter_map(char::from_u32)}
fn runs(f:impl Fn(char)->bool)->R{
  let v:Vec<u32>=all().filter(|c|f(*c)).map(|c|c as u32).collect();
  let mut o:R=vec![]; let mut i=0;
  while i<v.len(){ let mut j=i; while j+1<v.len()&&v[j+1]==v[j]+1{j+=1;}
    if j>i{o.push((v[i],v[j],1)); i=j+1; continue;}
    while j+1<v.len()&&v[j+1]==v[j]+2&&!(j+2<v.len()&&v[j+2]==v[j+1]+1){j+=1;}
    o.push((v[i],v[j],if j>i{2}else{1})); i=j+1; }
  o }
fn last(s:&str)->char{s.to_lowercase().chars().last().unwrap()}
fn cased(c:char)->bool{last(&format!("{c}Σ"))=='ς'}
fn ignorable(c:char)->bool{last(&format!("A{c}Σ"))=='ς'&&!cased(c)}
// Four printable six-bit digits per word, low digit first, so that a whole
// table is one source token.
fn words(name:&str,doc:&str,w:&[u64]){
  print!("/// {doc}\nstatic {name}: &[u8] = b\"");
  for x in w{let mut x=*x&0xff_ffff; for _ in 0..4{let d=(x&63) as u8+35; print!("{}",(if d>=b'\\'{d+1}else{d}) as char); x>>=6;}}
  println!("\";");
}
// A run is its first scalar, doubled plus one when only every second scalar belongs, then its last.
fn table(name:&str,doc:&str,r:&R){let w:Vec<u64>=r.iter().flat_map(|(a,b,s)|[(*a as u64)*2+(*s as u64-1),*b as u64]).collect(); words(name,doc,&w);}
fn main(){
  println!("{}",include_str!("unicode-tables.txt").trim_end());
  let v=char::UNICODE_VERSION; assert_eq!(v.0,17);
  table("ALPHABETIC","Runs of `char::is_alphabetic` above ASCII.",&runs(|c|c.is_alphabetic()));
  table("NUMERIC","Runs of `char::is_numeric` above ASCII.",&runs(|c|c.is_numeric()));
  table("LOWERCASE","Runs of `char::is_lowercase` above ASCII.",&runs(|c|c.is_lowercase()));
  table("UPPERCASE","Runs of `char::is_uppercase` above ASCII.",&runs(|c|c.is_uppercase()));
  table("TITLECASE","Cased scalars that are neither lowercase nor uppercase.",&runs(|c|cased(c)&&!c.is_lowercase()&&!c.is_uppercase()));
  table("IGNORABLE","Scalars that the final sigma rule looks past, above ASCII.",&runs(ignorable));
  let mut single:Vec<(u32,u32)>=vec![]; let mut multi:Vec<u64>=vec![];
  for c in all(){let u:Vec<char>=c.to_uppercase().collect();
    if u.len()>1{multi.push(c as u64); for k in 0..3{multi.push(u.get(k).map_or(0,|x|*x as u64));}}
    else if u[0]!=c{single.push((c as u32,(u[0] as u32).wrapping_sub(c as u32)));}}
  let mut w=vec![]; let mut i=0;
  while i<single.len(){let mut j=i; let d=single[i].1;
    let s=if i+1<single.len()&&single[i+1].1==d&&single[i+1].0-single[i].0<=2{single[i+1].0-single[i].0}else{1};
    while j+1<single.len()&&single[j+1].1==d&&single[j+1].0-single[j].0==s{j+=1;}
    w.extend([(single[i].0 as u64)*2+(s as u64-1),single[j].0 as u64,d as u64]); i=j+1;}
  words("UPPER_RUNS","Runs with one uppercase scalar: the run, then the distance to it modulo 2^24.",&w);
  words("UPPER_LONG","Scalars whose uppercase has two or three scalars; zero fills the rest.",&multi);
}
