"use strict";
// Dependency-free DOM/Fetch simulation; not a rendered browser test.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const defaults = {city:"New York",timezone:"America/New_York",theme:"after-hours",hour_format:"12"};
let stored = {...defaults};
function context(mode) {
  const elements = new Map();
  const intervals = [];
  const get = id => {
    if (!elements.has(id)) elements.set(id,{textContent:"",value:"",disabled:true,
      addEventListener(name,fn){this[name]=fn;}});
    return elements.get(id);
  };
  const document = {documentElement:{dataset:{}},querySelector: s=>get(s.slice(1)),
                    getElementById:get,addEventListener(){}};
  let offline = false;
  const fetch = async (url,options={}) => {
    if (offline) throw Error("offline");
    if (mode==="display") {
      assert.equal(url,"api/display");
      return {ok:true,json:async()=>({...stored})};
    }
    assert.equal(url,"api/settings");
    if (options.method==="POST") {
      assert.equal(options.headers["X-Daylight-CSRF"], "test-token");
      stored = JSON.parse(options.body);
      return {ok:true,json:async()=>({...stored})};
    }
    return {ok:true,json:async()=>({preferences:{...stored},csrf:"test-token"})};
  };
  const sandbox = {document,fetch,Intl,Date,AbortSignal,setInterval:(fn,ms)=>intervals.push({fn,ms})};
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../daylight/web",mode+".js"),"utf8"),sandbox);
  return {get,document,intervals,offline:()=>{offline=true}};
}
const drain = () => new Promise(resolve=>setImmediate(resolve));
(async()=>{
  const display=context("display");
  await drain();
  assert.equal(display.get("city").textContent,"New York");
  assert.match(display.get("clock").textContent,/^\d{1,2}:\d{2}$/);
  assert.match(display.get("period").textContent,/^(AM|PM)$/);
  const settings=context("settings");
  await drain();
  assert.equal(settings.get("save").disabled,false);
  settings.get("city").value="Jerusalem";
  settings.get("timezone").value="Asia/Jerusalem";
  settings.get("theme").value="morning-paper";
  settings.get("hour_format").value="24";
  await settings.get("preferences").submit({preventDefault(){}});
  assert.match(settings.get("status").textContent,/Saved/);
  assert.equal(stored.city,"Jerusalem");
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.equal(display.get("city").textContent,"Jerusalem");
  assert.equal(display.get("period").textContent,"");
  assert.equal(display.document.documentElement.dataset.theme,"morning-paper");
  display.offline();
  await display.intervals.find(i=>i.ms===15000).fn();
  assert.match(display.get("connection").textContent,/Offline/);
  assert.equal(display.get("city").textContent,"Jerusalem");
  console.log("PASS: JS clock, settings load/save, refresh, theme, 24-hour, offline retention (simulated DOM)");
})().catch(e=>{console.error(e);process.exitCode=1});
