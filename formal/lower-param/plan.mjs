#!/usr/bin/env node
// Untrusted search for scalar cutpoints and storage maps. Lean independently
// parses selected IR, decodes the supplied bytes and checks every proposal.
import {readFileSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const abi = [7,6,2,1,8,9];
const reg = r => '.reg ' + r;
const frame = distance => '.frame ' + distance;
const input = location => 'input:' + location;
const literal = bits => 'literal:' + BigInt.asUintN(64,BigInt(bits)).toString();
const offset = (location,bits) => 'offset:' + location + ':' + BigInt.asUintN(64,bits).toString();
// Mirror of Atom.add in LowerParamStorage.lean.
function add(atom,displacement) {
  const bits = BigInt(displacement);
  if (atom.startsWith('literal:')) return literal(BigInt(atom.slice(8))+bits);
  if (atom.startsWith('input:')) return offset(atom.slice(6),bits);
  const cut = atom.lastIndexOf(':');
  return offset(atom.slice(7,cut),BigInt(atom.slice(cut+1))+bits);
}
function check(ok, message) { if (!ok) throw new Error(message); }
function nat(text, description) {
  check(typeof text === 'string' && /^[0-9]+$/.test(text), 'invalid ' + description);
  const value = Number(text);
  check(Number.isSafeInteger(value), 'unrepresentable ' + description);
  return value;
}
function words(line) { return line.match(/"(?:[^"\\]|\\.)*"|\S+/g) ?? []; }
function functions(text) {
  check(typeof text === 'string', 'IR input must be text');
  const lines = text.trimEnd().split(/\r?\n/);
  check(lines[0] === 'valvalia-ir 1', 'expected canonical valvalia IR');
  const blocks = [];
  blocks.withoutStorage = new Set([0]);
  let active = null, types = 0;
  for (const line of lines.slice(1)) {
    const tokens = words(line);
    if (tokens[0] === 'fn') {
      check(active === null && tokens.length >= 4, 'invalid function header');
      active = {id:blocks.length,header:tokens,body:[]};
    } else if (line === 'endfn') {
      check(active !== null, 'endfn outside a function');
      blocks.push(active);
      active = null;
    } else if (active !== null) {
      active.body.push(line);
    } else {
      check(['source','type'].includes(tokens[0]), 'unsupported row outside a function');
      if (tokens[0] === 'type') {
        if (tokens[2] === 'array' && tokens[4] === '0' && tokens.length === 5)
          blocks.withoutStorage.add(types);
        types++;
      }
    }
  }
  check(active === null, 'incomplete selected IR function table');
  return blocks;
}
function selected(text, functionId) {
  check(Number.isSafeInteger(functionId) && functionId >= 0, 'invalid numeric function ID');
  const table = functions(text), block = table[functionId];
  check(block, 'selected numeric function is absent');
  const params = nat(block.header[2],'parameter count'), source = block.header.slice(4);
  check(source.length === 0 || source.length === 2 && source[0] === 'file',
    'unsupported function header suffix');
  check(params > 0 && params <= abi.length && block.header[3] === '3',
    'require one to six parameters and i64 result');
  const locals = [];
  let at = 0;
  while (words(block.body[at] ?? '')[0] === 'local') {
    const tokens = words(block.body[at++]);
    check(tokens.length === 4 && /^".*"$/.test(tokens[1]) &&
      ['let','mut'].includes(tokens[3]), 'invalid selected local');
    const type = Number(tokens[2]), empty = table.withoutStorage.has(type);
    check(empty || type === 3 || type === 4, 'a local is neither a word nor without storage');
    locals.push({name:tokens[1],type,empty,mutable:tokens[3] === 'mut'});
  }
  check(params <= locals.length, 'missing parameter locals');
  const slot = value => {
    const i = nat(value,'local index');
    check(i < locals.length, 'local index is outside the selected declaration list');
    return i;
  };
  const code = block.body.slice(at).map((line,pc) => {
    const [location,...w] = words(line);
    check(/^@[0-9]+:[0-9]+(?::[0-9]+)?$/.test(location ?? ''),
      'missing canonical source location at selected row ' + pc);
    const common = {pc,location,text:line};
    if (w[0] === 'int' && w.length === 3) {
      check(/^[0-9]+$/.test(w[2]) && BigInt(w[2]) < (1n << 63n),
        'literal is outside the selected decoder fragment');
      check(!locals[slot(w[1])].empty, 'literal needs a word local');
      return {...common,kind:'literal',dst:slot(w[1]),bits:w[2]};
    }
    if (w[0] === 'unit' && w.length === 2) {
      check(locals[slot(w[1])].type === 0, 'unit row needs a local of type ()');
      return {...common,kind:'unit',dst:slot(w[1])};
    }
    if (w[0] === 'read' && w.length === 4 && ['copy','move'].includes(w[2])) {
      const dst = slot(w[1]), src = slot(w[3]);
      check(locals[dst].type === locals[src].type, 'read changes scalar type');
      return {...common,kind:w[2],dst,src,assign:false};
    }
    if (w[0] === 'assign' && w.length === 3) {
      const src = slot(w[1]), dst = slot(w[2]);
      check(locals[dst].type === locals[src].type, 'assignment changes scalar type');
      return {...common,kind:'move',dst,src,assign:true};
    }
    if (w[0] === 'drop' && w.length === 2) return {...common,kind:'drop',src:slot(w[1])};
    if (w[0] === 'return' && w.length === 2) return {...common,kind:'return',src:slot(w[1])};
    throw new Error('unsupported selected IR row ' + pc + ': ' + line);
  });
  check(code.length > 0 && code.at(-1).kind === 'return' &&
    code.slice(0,-1).every(i => i.kind !== 'return'),
    'require a single final return in a scalar transfer body');
  return {functionId,name:block.header[1],params,locals,code};
}
function uses(row) {
  return ['copy','move','return'].includes(row.kind) ? [row.src] : [];
}
function kills(row) {
  if (['literal','unit','copy'].includes(row.kind)) return [row.dst];
  if (row.kind === 'move') return [row.dst,row.src];
  if (row.kind === 'drop' || row.kind === 'return') return [row.src];
  throw new Error('unsupported liveness row');
}
function sourceCuts(source) {
  const live = Array(source.code.length+1);
  live[source.code.length] = [];
  for (let pc = source.code.length-1; pc >= 0; pc--) {
    const row = source.code[pc], dead = new Set(kills(row));
    live[pc] = [...new Set([...uses(row),...live[pc+1].filter(i => !dead.has(i))])]
      .sort((a,b) => a-b);
  }
  let slots = source.locals.map((decl,i) => i < source.params ?
    {type:decl.type,atom:decl.empty ? null : input(reg(abi[i]))} : null);
  const cuts = [{pc:0,locals:slots.slice(),live:live[0],returned:null}];
  for (const row of source.code) {
    const before = slots;
    slots = before.slice();
    let returned = null;
    if (row.kind === 'literal') {
      check(slots[row.dst] === null, 'literal destination is already initialized');
      slots[row.dst] = {type:source.locals[row.dst].type,atom:literal(row.bits)};
    } else if (row.kind === 'unit') {
      check(slots[row.dst] === null, 'unit destination is already initialized');
      slots[row.dst] = {type:0,atom:null};
    } else {
      const value = before[row.src];
      check(value !== null, 'selected row consumes or reads an empty local at ' + row.pc);
      if (row.kind === 'copy') {
        check(before[row.dst] === null, 'copy destination is already initialized');
        slots[row.dst] = value;
      } else if (row.kind === 'move') {
        check(row.assign || before[row.dst] === null, 'move destination is already initialized');
        check(before[row.dst] === null || source.locals[row.dst].mutable,
          'assignment overwrites an immutable local');
        slots[row.src] = null;
        slots[row.dst] = value;
      } else if (row.kind === 'drop') {
        slots[row.src] = null;
      } else if (row.kind === 'return') {
        check(value.type === 3, 'selected return value is not i64');
        slots[row.src] = null;
        check(slots.every(v => v === null), 'selected return leaves initialized locals');
        returned = value.atom;
      } else {
        throw new Error('unsupported scalar source transition');
      }
    }
    cuts.push({pc:returned === null ? row.pc+1 : 2*source.code.length,
      locals:slots.slice(),live:returned === null ? live[row.pc+1] : [],returned});
  }
  return cuts;
}
function nativeCuts(region) {
  check(region && Array.isArray(region.instructions) &&
    Number.isSafeInteger(region.nativeStart) && Number.isSafeInteger(region.start) &&
    Number.isSafeInteger(region.frameBytes), 'missing extracted native region');
  const rows = region.instructions;
  check(rows.length > 0, 'empty native region');
  const addresses = new Map(), frames = new Set();
  const frameLocation = ins => {
    const distance = -ins.displacement;
    check(ins.base === 5 && Number.isSafeInteger(distance) && distance >= 8 &&
      distance <= region.frameBytes && distance % 8 === 0,
      'unsupported or unbounded native frame access');
    frames.add(distance);
    return frame(distance);
  };
  const register = r => {
    check(Number.isInteger(r) && r >= 0 && r < 16, 'invalid native register');
    return reg(r);
  };
  const writable = r => {
    register(r);
    check(![4,5,12,13].includes(r), 'native write to a protected register');
  };
  for (const ins of rows) {
    check(Number.isSafeInteger(ins.at) && Number.isSafeInteger(ins.size) && ins.size > 0 &&
      ins.at >= region.start && !addresses.has(ins.at), 'invalid native instruction location');
    addresses.set(ins.at,ins);
    check(['imm','mov','lea','store','load','nop','jmp','return'].includes(ins.kind),
      'unsupported native transfer instruction: ' + ins.kind);
    if (ins.kind === 'imm') {
      writable(ins.dst);
      check(/^[0-9]+$/.test(ins.value), 'invalid native literal');
    } else if (ins.kind === 'mov') {
      check(ins.width === 8, 'native transfer is not a full-word move');
      writable(ins.dst); register(ins.src);
    } else if (ins.kind === 'lea') {
      check(ins.base === 5, 'address is not relative to the frame');
      writable(ins.dst);
    } else if (ins.kind === 'store' || ins.kind === 'load') {
      frameLocation(ins);
      if (ins.kind === 'load') writable(ins.reg); else register(ins.reg);
    } else if (ins.kind === 'jmp') {
      check(Number.isSafeInteger(ins.target) && ins.target > ins.at,
        'native transfer control must advance');
    }
  }
  const locations = [...Array.from({length:16},(_,r) => reg(r)),
    ...[...frames].sort((a,b) => a-b).map(frame)];
  let cells = Object.fromEntries(locations.map(loc => [loc,input(loc)]));
  let at = region.start, returned = null;
  const nativePC = file => region.nativeStart + file-region.start;
  const snapshots = [{step:0,pc:nativePC(at),offset:0,cells:{...cells},returned}];
  const seen = new Set();
  while (returned === null) {
    check(!seen.has(at), 'native proposal search encountered a cycle');
    seen.add(at);
    const ins = addresses.get(at);
    check(ins, 'native trace leaves the supplied instruction boundaries');
    let next = at+ins.size;
    cells = {...cells};
    if (ins.kind === 'imm') cells[reg(ins.dst)] = literal(ins.value);
    else if (ins.kind === 'mov') cells[reg(ins.dst)] = cells[reg(ins.src)];
    else if (ins.kind === 'lea') cells[reg(ins.dst)] = add(cells[reg(ins.base)],ins.displacement);
    else if (ins.kind === 'store') cells[frame(-ins.displacement)] = cells[reg(ins.reg)];
    else if (ins.kind === 'load') cells[reg(ins.reg)] = cells[frame(-ins.displacement)];
    else if (ins.kind === 'jmp') next = ins.target;
    else if (ins.kind === 'return') { returned = cells[reg(0)]; next = at; }
    snapshots.push({step:snapshots.length,by:ins,pc:nativePC(next),offset:next-region.start,
      cells,returned});
    at = next;
  }
  return {snapshots,locations};
}

// The first instruction after which no location holds a live word any more.
function lostWord(atom,natives) {
  const has = s => Object.values(s.cells).includes(atom);
  const at = natives.findIndex((s,i) => i > 0 && has(natives[i-1]) && !has(s));
  return at < 0 ? null : {atom,offset:natives[at].by.at-natives.start,instruction:natives[at].by.kind};
}

/** Return {maps, source, natives, matches, lost, observations}.
 *  When a live word has no location, maps is empty and lost names the word and
 *  the instruction that overwrote its last copy.
 *  maps contains {address, locations}, where location strings are Lean Loc
 *  constructors such as ".reg 7" and ".frame 48". Dead entries are ".reg 0".
 *  A returned proposal is not evidence of acceptance. In particular observed
 *  terminal disagreement is reported, and must be refused by the Lean checker.
 */
export {functions,selected};
export function plan(irText, functionId, region) {
  const source = selected(irText,functionId);
  source.cuts = sourceCuts(source);
  const {snapshots:natives,locations} = nativeCuts(region);
  natives.start = region.start;
  const terminal = natives.at(-1), maps = [], matches = [];
  let previous = 0, lost = null;
  for (let cut = 0; cut < source.cuts.length; cut++) {
    const q = source.cuts[cut];
    let chosen = -1, mapping = null;
    if (q.returned !== null) {
      chosen = natives.length-1;
      mapping = Array(source.locals.length).fill(reg(0));
    } else {
      for (let index = previous; index < natives.length; index++) {
        const native = natives[index];
        if (native.returned !== null) break;
        const proposed = Array(source.locals.length).fill(reg(0));
        let complete = true;
        for (const local of q.live) {
          const value = q.locals[local];
          check(value !== null, 'source liveness names an empty slot at cut ' + cut);
          if (source.locals[local].empty) continue;
          const location = locations.find(loc => native.cells[loc] === value.atom);
          if (location === undefined) { complete = false; break; }
          proposed[local] = location;
        }
        if (complete) { chosen = index; mapping = proposed; break; }
      }
    }
    if (chosen < 0) {
      const gone = q.live.map(i => q.locals[i].atom).filter(atom => atom !== null)
        .map(atom => lostWord(atom,natives)).find(word => word !== null) ?? null;
      lost = {sourceCut:cut,sourcePC:q.pc,word:gone};
      maps.length = 0;
      break;
    }
    maps.push({address:natives[chosen].pc,locations:mapping});
    matches.push({sourceCut:cut,sourcePC:q.pc,nativeStep:chosen,
      nativeOffset:natives[chosen].offset,liveCount:q.live.length});
    previous = chosen;
  }
  const restoration = [3,14,15].map(r => ({location:reg(r),expected:input(reg(r)),
    actual:terminal.cells[reg(r)],restored:terminal.cells[reg(r)] === input(reg(r))}));
  const expectedReturn = source.cuts.at(-1).returned;
  if (lost === null && expectedReturn !== terminal.returned)
    lost = {sourceCut:source.cuts.length-1,sourcePC:source.cuts.at(-1).pc,word:lostWord(expectedReturn,natives)};
  return {maps,source,natives,matches,lost,observations:{
    expectedReturn,actualReturn:terminal.returned,
    returnMatches:expectedReturn === terminal.returned,
    restoration,allSavedRestored:restoration.every(r => r.restored)
  }};
}
function main(args) {
  check(args.length === 4, 'usage: plan.mjs IR FUNCTION_ID REGION_JSON OUTPUT_JSON');
  const result = plan(readFileSync(args[0],'utf8'),nat(args[1],'function ID'),
    JSON.parse(readFileSync(args[2],'utf8')));
  writeFileSync(args[3],JSON.stringify(result,null,2)+'\n');
  console.log('proposed '+result.maps.length+' source cuts across '+result.natives.length+
    ' native snapshots; returnMatches='+result.observations.returnMatches+
    ', savedRestored='+result.observations.allSavedRestored);
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try { main(process.argv.slice(2)); }
  catch (error) { console.error(error.message); process.exitCode = 1; }
}
