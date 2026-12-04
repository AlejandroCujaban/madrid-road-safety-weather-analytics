// QUÉ: Simular contenedores y eventos de Plotly sin dependencias de navegador.
// POR QUÉ: Un cambio de figura puede perder dimensiones sin cambiar su contenedor.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
let resize, mutation, scheduled, afterplot;
let visible = true;
const calls = [];
const plot = {_fullLayout: {width: 700, height: 450}, on: (_, fn) => {afterplot = fn;}};
const container = {
    clientWidth: 700, clientHeight: 450,
    querySelector: () => plot, getClientRects: () => visible ? [{}] : []
};
const context = {
    WeakSet, Set, Array, Math,
    ResizeObserver: class {constructor(fn) {resize = fn;} observe() {}},
    MutationObserver: class {constructor(fn) {mutation = fn;} observe() {}},
    document: {documentElement: {}, querySelectorAll: () => [container]},
    requestAnimationFrame: fn => {scheduled = fn; return 1;},
    window: {Plotly: {relayout: (_, size) => {
        calls.push(size);
        Object.assign(plot._fullLayout, size);
        afterplot();
        return Promise.resolve();
    }}}
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,
    '../src/frontend/assets/dashboard_resize.js'), 'utf8'), context);
function flush() {const fn = scheduled; scheduled = null; if (fn) fn();}
flush();
assert.equal(calls.length, 0);
container.clientWidth = 320;
resize([{target: container}]); flush(); flush();
assert.equal(calls.length, 1);
assert.equal(plot._fullLayout.width, 320);
// Una actualización de datos restaura una altura antigua, sin resize de ventana.
plot._fullLayout.height = 100;
afterplot(); flush(); flush();
assert.equal(calls.length, 2);
assert.equal(plot._fullLayout.height, 450);
visible = false;
container.clientHeight = 600;
resize([{target: container}]); flush();
assert.equal(calls.length, 2);
visible = true;
resize([{target: container}]); flush(); flush();
assert.equal(calls.length, 3);
mutation(); afterplot(); flush();
assert.equal(calls.length, 3); // No crea un ciclo al terminar el redibujado.
console.log('Reajuste aprobado: ancho, figura nueva, ocultar/mostrar y ausencia de ciclos.');

// La actualización de datos puede restablecer la cámara sin variar el contenedor.
let zoom = 9, jumps = 0, fits = 0;
const canvas = {clientWidth: 220, clientHeight: 585, style: {}};
const map = {
    getContainer: () => canvas,
    resize: () => {},
    getCenter: () => ({toArray: () => [-3.69, 40.47]}),
    getZoom: () => zoom,
    fitBounds: () => {fits++; zoom = 12;},
    jumpTo: camera => {jumps++; zoom = camera.zoom;}
};
plot._fullLayout._size = {l: 0, r: 100, t: 15, b: 0};
plot._fullLayout.map = {domain: {x: [0, 1], y: [0, 1]}, _subplot: {map}};
plot._fullLayout.meta = {map_bounds: [[-3.9, 40.3], [-3.5, 40.7]]};
container.id = 'daily-map';
afterplot(); flush();
assert.equal(zoom, 12);
zoom = 9;
afterplot(); flush();
assert.equal(zoom, 12);
assert.equal(jumps, 1);
container.id = 'concentration';
zoom = 9;
afterplot(); flush();
assert.equal(zoom, 12);
assert.equal(fits, 1); // Ambos mapas reutilizan el mismo encuadre.
console.log('Cámara restaurada tras cambiar datos; ambos mapas conservan la misma escala.');
