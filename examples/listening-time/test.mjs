import assert from "node:assert/strict";
import { render } from "./plugin.mjs";

const event = { viewId: "listening-time", controlId: "calculate", type: "activate" };
const labels = (duration, speed) => render({ event, values: { duration, speed } });
assert.equal(render().controls.filter(control => control.kind === "text").length, 2);
assert.equal(labels("90", "1,5").controls[0].label, "Tempo de escuta: 1 hora.");
assert.equal(labels("1:30:00", "1.25x").controls[0].label, "Tempo de escuta: 1 hora e 12 minutos.");
assert.equal(labels("1:00", "0,25").controls[0].label, "Tempo de escuta: 4 minutos.");
assert.equal(labels("0:01", "4").controls[0].label, "Tempo de escuta: 1 segundo.");
assert.equal(labels("123:60", "2").controls[0].label, "Informe uma duração válida. Exemplo: 90 ou 1:30:00.");
assert.equal(labels("20", "4,01").controls[0].label, "Informe uma velocidade de 0,25 até 4. Exemplo: 1,5.");
assert.equal(labels("90", "1,5").controls.find(c => c.id === "speed").value, "1,5");
assert.equal(labels("1\n2", "2").controls.find(c => c.id === "duration").value, "");
assert.equal(labels("90", "0").controls[0].kind, "heading");
console.log("10 checks passed");
