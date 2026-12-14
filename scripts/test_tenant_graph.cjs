'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {model}=require('../unincognito/static/tenant-graph.js');
const root={url:'subject:s',kind:'email_seed',identifier:'synthetic@example.org',hop:0};
const run={subject_id:'s',graph:{seed_url:root.url,nodes:[root,
 {url:'https://published.example/about',kind:'public_page',platform:'web',handle:'branch.one',hop:1,state:'ok'},
 {url:'https://github.com/branch-two',platform:'github',handle:'branch-two',hop:2,state:'ok'},
 {url:'https://medium.com/@लेखक',platform:'medium',handle:'लेखक',hop:3,state:'ok'}],edges:[
 {parent:root.url,target:'https://published.example/about',quote:'Synthetic public contact'},
 {parent:'https://published.example/about',target:'https://github.com/branch-two',quote:'Synthetic published link'},
 {parent:'https://github.com/branch-two',target:'https://medium.com/@लेखक',quote:'Synthetic bio link'}]}};
test('email seed remains exactly at the graph center',()=>{
 const view=model(run);assert.equal(view.root,root);assert.deepEqual(view.positions.get(root.url),{x:0,y:0});assert.equal(view.total,4);
});
test('saved branches retain actual edges and all three depth rings',()=>{
 const before=JSON.stringify(run),view=model(run);assert.deepEqual(view.links,run.graph.edges);assert.equal(view.nodes.length,3);
 const radii=view.nodes.map(node=>{const {x,y}=view.positions.get(node.url);return Math.hypot(x,y);});
 assert.ok(radii[0]<radii[1]&&radii[1]<radii[2]);assert.equal(JSON.stringify(run),before);
});
test('isolated nodes do not acquire invented connections',()=>{
 const view=model({...run,graph:{...run.graph,edges:[]}});assert.equal(view.nodes.length,3);assert.equal(view.links.length,0);
});
test('empty result retains a seed without falsely declaring a discovery',()=>{
 const view=model({subject_id:'s',graph:{nodes:[root],edges:[]}});assert.equal(view.nodes.length,0);assert.equal(view.total,1);assert.equal(view.links.length,0);
});
test('handle filters preserve dots, dashes and non-ASCII identifiers',()=>{
 for(const handle of ['branch.one','branch-two','लेखक']){const view=model(run,handle);assert.equal(view.nodes.length,1);assert.equal(view.nodes[0].handle,handle);}
});
test('excluded and absent leads require explicit inclusion; possible namesakes stay visible',()=>{
 const nodes=[{url:'a',state:'absent',namesake_status:'context_match'},{url:'b',state:'ok',namesake_status:'excluded'},
  {url:'c',state:'ok',namesake_status:'possible_namesake'}];
 const sample={subject_id:'s',graph:{nodes:[root,...nodes],edges:[]}};
 assert.deepEqual(model(sample).nodes.map(n=>n.url),['c']);assert.equal(model(sample,'',true).nodes.length,3);
});
test('public profile seed is rendered once at the center',()=>{
 const seed={url:'https://github.com/seed',provided_seed:true,hop:0};
 const view=model({subject_id:'s',graph:{nodes:[seed],edges:[]}});assert.equal(view.root,seed);assert.equal(view.nodes.length,0);
});
