#!/usr/bin/env node
// Validate every function of each source against its emitted bytes.
//   accepted  Lean proved that the bytes return what the IR returns, for every input
//   refused   Lean decoded both sides and proved that no certificate can exist
//   unproved  a word that the IR still reads is gone, yet the result is right:
//             no certificate and no counterexample
//   declined  outside the slice
// Only accepted is a pass. The exit status is 1 after a refused or unproved body.
// This program only proposes. An acceptance or a refusal that Lean does not
// prove stops the run.
import {readFileSync,writeFileSync,mkdirSync,rmSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {resolve,join,basename,delimiter} from 'node:path';
import {extract} from './extract.mjs';
import {plan,functions,selected} from './plan.mjs';

function ensure(ok,message) { if (!ok) throw new Error(message); }
const args = process.argv.slice(2), options = {};
while (args[0]?.startsWith('--')) options[args.shift().slice(2)] = args.shift();
const [compilerArg,leanArg,outArg,...sources] = args;
ensure(sources.length,'usage: validate.mjs [--jobs N] [--only NAME] COMPILER LEAN OUTPUT SOURCE...');
const compiler = resolve(compilerArg), lean = resolve(leanArg), out = resolve(outArg);
const jobs = Number(options.jobs ?? 4);
mkdirSync(out,{recursive:true});
const env = {...process.env,LEAN_PATH:out+delimiter+process.env.LEAN_PATH};
const kernelLog = [];

function run(exe,argv,allowFailure = false) {
  return new Promise((done,fail) => {
    const child = spawn(exe,argv,{env}); let text = '';
    child.stdout.on('data',d => text += d); child.stderr.on('data',d => text += d);
    child.on('error',fail);
    child.on('close',status => status === 0 || allowFailure ? done({status,text}) :
      fail(new Error([exe,...argv].join(' ')+'\nexit '+status+'\n'+text.slice(0,4000))));
  });
}
async function pool(items,work) {
  const results = Array(items.length); let next = 0;
  await Promise.all(Array.from({length:Math.min(jobs,items.length)},async () => {
    while (next < items.length) { const i = next++; results[i] = await work(items[i],i); }
  }));
  return results;
}
async function prove(name,body) {
  const path = join(out,name+'.lean'); writeFileSync(path,body);
  const {text} = await run(lean,['-j1','-DwarningAsError=true','-o',join(out,name+'.olean'),path]);
  kernelLog.push(text);
}

const mask = (1n << 64n) - 1n;
/** Distinct words in the argument registers, a plausible frame, junk elsewhere.
 * All are multiplied by one factor: results that agree by chance under one
 * factor differ under the next. */
const factors = [1n,3n,1000003n];
function counterInput(location,factor) { return plainInput(location)*factor; }
function plainInput(location) {
  const [kind,text] = location.slice(1).split(' '), n = Number(text);
  if (kind === 'frame') return BigInt(100000+n);
  const argument = [7,6,2,1,8,9].indexOf(n);
  return argument >= 0 ? BigInt(7+argument) :
    ({4:8048n,5:8192n,12:16384n,13:4096n})[n] ?? BigInt(200+n);
}
function evaluate(atom,factor) {
  if (atom.startsWith('literal:')) return BigInt(atom.slice(8));
  if (atom.startsWith('input:')) return counterInput(atom.slice(6),factor);
  const cut = atom.lastIndexOf(':');
  return (counterInput(atom.slice(7,cut),factor)+BigInt(atom.slice(cut+1))) & mask;
}
function leanAtom(atom) {
  if (atom.startsWith('literal:')) return '(.literal '+atom.slice(8)+')';
  ensure(atom.startsWith('input:'),'an IR result is a parameter or a literal');
  return '(.input ('+atom.slice(6)+'))';
}
const counterCells = factor => 'def counterInputs : Cells := fun loc => match loc with\n'+
  '  | .frame d => BitVec.ofNat 64 ((100000+d)*'+factor+')\n'+
  '  | .reg r => (['+Array.from({length:16},(_,r) => counterInput('.reg '+r,factor)).join(',')+
  '][r.val]?).getD 0\n';

function wrapper(name,fn,table) {
  // One closed caller per function, so that the ELF has one direct call to it.
  const locals = [], rows = [];
  for (const line of fn.body.filter(l => l.startsWith('local ')).slice(0,Number(fn.header[2]))) {
    const type = Number(line.match(/ (\d+) (?:let|mut)$/)[1]), i = locals.length;
    locals.push('local "$" '+type+' let');
    rows.push(type === 0 ? '@1:1 unit '+i : table.withoutStorage.has(type) ?
      '@1:1 array '+i : '@1:1 int '+i+' '+(7+i));
  }
  const result = locals.length;
  return ['fn "'+name+'" 0 3',...locals,'local "$" 3 let',...rows,
    '@1:1 call '+[result,fn.id,...locals.keys()].join(' '),'@1:1 return '+result,'endfn'];
}
function certificate(module,rowsModule,fid,region,proposal) {
  const {expectedReturn,actualReturn,returnMatches,allSavedRestored,restoration} = proposal.observations;
  // The path only goes forward, so its instructions bound its steps.
  const fuel = Math.max(512,region.instructions.length+1);
  const head = 'import '+rowsModule+'\nimport LowerParamValidate\n'+
    'set_option maxRecDepth 65536\nset_option maxHeartbeats 40000000\n'+
    'open Vva Vva.IRStep Vva.LowerParamStorage Vva.LowerParamValidate\nnamespace '+module+'\n'+
    'def rows := '+rowsModule+'.rows\ndef functionId : Nat := '+fid+'\n'+
    'def basePC : Nat := '+region.nativeStart+'\ndef frameBytes : Nat := '+region.frameBytes+'\n'+
    'def regionBytes : List LowerDecode.Byte := ['+region.bytes.join(',')+']\n'+
    'def f : LowerParamIR.Function := (LowerParamIR.decode rows functionId).getD ⟨0,⟨.vector,[],[]⟩⟩\n'+
    'theorem decodedIR : LowerParamIR.decode rows functionId = some f := by decide\n'+
    'def code : LowerParamDecode.Code := (LowerParamDecode.decode regionBytes basePC frameBytes).getD []\n'+
    'theorem decodedBytes : LowerParamDecode.decode regionBytes basePC frameBytes = some code := by decide\n';
  const foot = names => ['decodedIR','decodedBytes',...names].map(n => '#print axioms '+n).join('\n')+
    '\nend '+module+'\n';
  if (returnMatches && allSavedRestored && proposal.maps.length) {
    return {verdict:'accepted',text:head+'def maps : List Mapping := [\n'+
      proposal.maps.map(m => '  ⟨'+m.address+',['+m.locations.join(',')+']⟩').join(',\n')+']\n'+
      'theorem accepted : validateIR rows functionId regionBytes basePC frameBytes '+fuel+' maps = true := by decide\n'+
      'theorem core : validate f regionBytes basePC frameBytes '+fuel+' maps = true := by\n'+
      '  simpa only [validateIR,decodedIR] using accepted\n'+
      'def everyReturn := every_terminal_execution core\ndef returnExists := normal_return core\n'+
      'def everyCut := every_execution_at_cut core\n'+
      foot(['accepted','core','everyReturn','returnExists','everyCut'])};
  }
  const factor = returnMatches ? 1n :
    factors.find(k => evaluate(expectedReturn,k) !== evaluate(actualReturn,k));
  ensure(factor,module+': no counterexample input separates the results');
  const result = 'LowerParamDecode.runTerminal code '+fuel+' (initialNative basePC)';
  const run = head+counterCells(factor)+
    'def nativeEnd := ('+result+').getD (initialNative basePC)\n'+
    'theorem nativeFound : '+result+' = some nativeEnd := present_getD (by decide) _\n';
  const anyPlan = 'theorem refused (fuel : Nat) (maps : List Mapping) :\n'+
    '    validateIR rows functionId regionBytes basePC frameBytes fuel maps = false := by\n'+
    '  simp only [validateIR,decodedIR]\n';
  if (!returnMatches) {
    const expected = evaluate(expectedReturn,factor), actual = evaluate(actualReturn,factor);
    return {verdict:'refused',expected,actual,text:run+
      'theorem returnShape : terminalAtom (LowerParamIR.cuts f.program f.params) '+
        leanAtom(expectedReturn)+' = true := by decide\n'+
      'theorem irReturns : evalAtom counterInputs '+leanAtom(expectedReturn)+' = '+expected+' := by decide\n'+
      'theorem nativeReturns : (LowerParamDecode.evalState counterInputs nativeEnd).returned = some '+actual+' := by decide\n'+
      anyPlan+'  exact wrong_return_refuses decodedBytes returnShape\n'+
      '    (LowerParamDecode.runTerminal_sound nativeFound counterInputs) nativeReturns (by decide) fuel maps\n'+
      foot(['returnShape','irReturns','nativeFound','nativeReturns','refused'])};
  }
  if (allSavedRestored) return {verdict:'unproved'};
  const broken = restoration.find(r => !r.restored).location;
  return {verdict:'refused',saved:broken,text:run+anyPlan+
    '  exact bad_saved_refuses decodedBytes (LowerParamDecode.runTerminal_sound nativeFound counterInputs)\n'+
    '    (by decide) (loc := '+broken+') (by decide) (by decide) fuel maps\n'+
    foot(['nativeFound','refused'])};
}

const report = [], reasons = new Map();
function decline(source,name,stage,error) {
  const reason = stage+': '+error.message.split('\n')[0].replace(/ (?:at|row) \d+.*$/,'');
  reasons.set(reason,(reasons.get(reason) ?? 0)+1);
  return {source,name,verdict:'declined',reason};
}
for (const [index,path] of sources.entries()) {
  const source = basename(path), stem = join(out,'source'+index), irPath = stem+'.vvair';
  if (path.endsWith('.vvair')) writeFileSync(irPath,readFileSync(path));
  else await run(compiler,['ir',path,'--no-store','-o',irPath]);
  const text = readFileSync(irPath,'utf8');
  let table;
  try { table = functions(text); }
  catch (error) {
    // Count the bodies of a file whose tables are outside the slice.
    for (const [,name] of text.matchAll(/^fn "([^"]+)" /gm))
      if (!options.only || name === options.only) report.push(decline(source,name,'IR',error));
    continue;
  }
  const chosen = [];
  for (const fn of table) {
    const name = JSON.parse(fn.header[1]);
    if (options.only && name !== options.only) continue;
    try { selected(text,fn.id); chosen.push({fn,name}); }
    catch (error) { report.push(decline(source,name,'IR',error)); }
  }
  if (!chosen.length) continue;
  const wrapped = stem+'.wrapped.vvair', rowsModule = 'Rows'+index;
  writeFileSync(wrapped,text.trimEnd()+'\n'+chosen.flatMap(({fn}) =>
    wrapper('validate_'+fn.id,fn,table)).join('\n')+'\n');
  await run(compiler,['check',wrapped,'--no-store']);
  await run(lean,['--run','formal/QuoteIR.lean',irPath,join(out,rowsModule+'.lean'),'Init',rowsModule]);
  await run(lean,['-j1','-DwarningAsError=true','-o',join(out,rowsModule+'.olean'),join(out,rowsModule+'.lean')]);
  report.push(...await pool(chosen,async ({fn,name}) => {
    const module = 'Validate'+index+'_'+fn.id, elf = join(out,module+'.elf');
    let region, proposal;
    await run(compiler,['build',wrapped,'--entry','validate_'+fn.id,'--no-opt','--no-store','-o',elf]);
    try { region = extract(readFileSync(elf)); proposal = plan(text,fn.id,region); }
    catch (error) { return decline(source,name,'native',error); }
    finally { rmSync(elf,{force:true}); }
    const {verdict,text:body,expected,actual,saved} = certificate(module,rowsModule,fn.id,region,proposal);
    if (body) await prove(module,body);
    return {source,name,verdict,bytes:region.bytes.length,lost:proposal.lost?.word ?? null,
      expected:expected?.toString(),actual:actual?.toString(),saved};
  }));
}
ensure(report.length,'no function was selected');
writeFileSync(join(out,'lean.log'),kernelLog.join('\n'));
const audit = await run('awk',['-f','formal/check-axiom-log.awk',join(out,'lean.log')],true);
ensure(audit.status === 0,'axiom audit: '+audit.text);
const count = verdict => report.filter(r => r.verdict === verdict).length;
for (const r of report) {
  if (r.verdict === 'accepted') console.log('accepted '+r.source+' '+r.name+': '+r.bytes+' bytes, every input');
  if (r.verdict === 'unproved') console.log('unproved '+r.source+' '+r.name+
    (r.lost ? ': '+r.lost.instruction+' at +'+r.lost.offset+' overwrote '+r.lost.atom : ''));
  if (r.verdict === 'refused') console.log('refused  '+r.source+' '+r.name+': '+(r.saved ?
    'saved '+r.saved+' is not restored' : 'IR returns '+r.expected+', bytes return '+r.actual)+
    (r.lost ? '; '+r.lost.instruction+' at +'+r.lost.offset+' overwrote '+r.lost.atom : ''));
}
for (const [reason,n] of [...reasons].sort((a,b) => b[1]-a[1])) console.log('declined '+n+': '+reason);
const summary = {functions:report.length,accepted:count('accepted'),refused:count('refused'),
  unproved:count('unproved'),declined:count('declined')};
console.log('functions '+summary.functions+', accepted '+summary.accepted+', refused '+summary.refused+
  ', unproved '+summary.unproved+', declined '+summary.declined);
writeFileSync(join(out,'summary.json'),JSON.stringify({...summary,report},null,2)+'\n');
if (summary.refused || summary.unproved) process.exitCode = 1;
