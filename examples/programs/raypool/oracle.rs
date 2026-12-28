use std::io::{self, Read};
type V = [f64;3];
fn add(a: V,b: V)->V { std::array::from_fn(|i|a[i]+b[i]) }
fn mul(a: V,k: f64)->V { a.map(|x| x*k) }
fn dot(a: V,b: V)->f64 { (0..3).map(|i|a[i]*b[i]).sum() }
fn unit(a: V)->V { let n=dot(a,a).sqrt(); if n==0. { a } else {mul(a,1./n)} }
fn show(a: V)->String { format!("{} {} {}",a[0],a[1],a[2]) }
fn vectors(){
    let b=[2.,-3.,5.];
    for a in [[1.,0.,0.],[0.;3],[-2.,3.,-4.]] {
        for label in ["owned","borrow"] {
            println!("{} {} {} {} {}",label,show(add(a,b)),show(mul(a,-1.5)),dot(a,b),show(unit(a)));
        }
    }
}
fn sub(a:V,b:V)->V { add(a,mul(b,-1.)) }
fn cross(a:V,b:V)->V {
    std::array::from_fn(|i|a[(i+1)%3]*b[(i+2)%3]-b[(i+1)%3]*a[(i+2)%3])
}
#[derive(Clone,Copy)]
struct Camera { w:usize,h:usize, eye:V, f:V, r:V, u:V, size:f64 }
impl Camera {
    fn ray(&self,x:usize,y:usize,dx:f64,dy:f64)->V {
        let scale=self.size/self.h as f64;
        let r=mul(self.r,(2.*(x as f64+dx)-self.w as f64)*scale);
        let u=mul(self.u,(self.h as f64-2.*(y as f64+dy))*scale);
        unit(add(add(self.f,r),u))
    }
}
struct Args<'a>(std::str::SplitWhitespace<'a>);
impl Args<'_> {
    fn num(&mut self)->f64 { self.0.next().unwrap().parse().unwrap() }
    fn id(&mut self)->usize { self.0.next().unwrap().parse().unwrap() }
    fn vec(&mut self)->V { [self.num(),self.num(),self.num()] }
}
fn main(){
    let mut input=String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut cam=Camera{w:1,h:1,eye:[0.;3],f:[0.,0.,1.],r:[1.,0.,0.],u:[0.,1.,0.],size:1.};
    for (n,line) in input.lines().enumerate(){
        let mut a=Args(line.split_whitespace());
        let error=|reason:&str|println!("error {} {}",n+1,reason);
        if line.len()>512 {error("length");continue}
        match a.0.next().unwrap_or("") {
            "vectors"=>vectors(),
            "camera"=>{
                let (w,h,eye,target,up,size)=(a.id(),a.id(),a.vec(),a.vec(),a.vec(),a.num());
                let f=unit(sub(target,eye));
                let r=unit(cross(up,f));
                if w==0 || h==0 || w>128 || h>128 || size<=0. {error("range")}
                else if dot(r,r)<0.01 {error("pose")}
                else {cam=Camera{w,h,eye,f,r,u:cross(f,r),size}}
            }
            "ray"=>{
                let p:Vec<_>=a.0.collect();
                if p.len()!=2 {error("count");continue}
                if let (Ok(x),Ok(y))=(p[0].parse(),p[1].parse()){
                    if x>=cam.w || y>=cam.h {error("range")}
                    else {println!("ray {}",show(cam.ray(x,y,0.5,0.5)))}
                } else {error("number")}
            }
            _=>error("command")
        }
    }
}
