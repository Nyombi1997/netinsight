// Horloge déterministe, sans serveur ni dépendance JavaScript supplémentaire.
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";

const tasks = [], requests = [], events = {};
const document = {
  body: {dataset:{page:"dashboard", activity:"/activity"}},
  hidden:false,
  addEventListener: (event,fn) => { events[event] = fn; },
  querySelector: () => ({value:"fixture"})
};
const fetch = async (url, options) => {
  requests.push({url,options});
  return {ok:true, status:options.headers["If-None-Match"] ? 304 : 200,
          headers:{get: () => '"fixture"'}};
};
const window = {};
runInNewContext(readFileSync(new URL("../../backend/static/js/polling.js",import.meta.url),"utf8"),
  {window, document, fetch, AbortSignal, setInterval:(fn,ms) => tasks.push({fn,ms})});
const {NI} = window;
for (const key of ["notifications","latest","dashboard","charts","capacities","backups","operators","audit","inventory"]) {
  NI.every(key, () => NI.poll("/"+key));
}
assert.deepEqual(tasks.map(t=>t.ms),[15000,15000,30000,30000,30000,30000,30000,30000,60000]);
async function minute() {
  for (let time=15000;time<=60000;time+=15000) {
    await Promise.all(tasks.filter(task=>time%task.ms===0).map(task=>task.fn()));
  }
}
await minute();
assert.equal(requests.length,21);
assert.equal(requests.filter(r=>r.options.headers["If-None-Match"]).length,12);
assert.ok(requests.every(r=>r.options.headers["X-NetInsight-Poll"]==="1"));
document.hidden=true;
await minute();
assert.equal(requests.length,21);
events.keydown({isTrusted:true});
document.hidden=false;
events.keydown({isTrusted:false});
assert.equal(requests.length,21);
events.keydown({isTrusted:true});
assert.equal(requests.at(-1).options.method,"POST");
assert.equal(requests.length,22);
let release;
NI.every("charts", () => new Promise(resolve => {release=resolve;}));
const task=tasks.at(-1);
const pending=task.fn();
const first=release;
void task.fn();
assert.equal(first,release);
release();
await pending;
console.log("OK · fréquences, requêtes conditionnelles, onglet masqué, activité et exclusion mutuelle");
