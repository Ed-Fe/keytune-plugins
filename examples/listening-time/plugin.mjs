const id = "listening-time";
const title = "Calculadora de tempo de escuta";

function durationSeconds(value) {
    const text = value.trim();
    if (/^\d{1,5}$/.test(text)) {
        const minutes = Number(text);
        return minutes > 0 && minutes <= 60000 ? minutes * 60 : null;
    }
    const fields = text.split(":");
    if (fields.length < 2 || fields.length > 3 ||
        !/^\d{1,4}$/.test(fields[0]) ||
        !fields.slice(1).every(field => /^[0-5]\d$/.test(field))) return null;
    const seconds = fields.reduce((total, field) => total * 60 + Number(field), 0);
    return seconds > 0 && seconds <= 3600000 ? seconds : null;
}

function speedHundredths(value) {
    const match = /^(\d)(?:[.,](\d{1,2}))?(?:\s*[xX])?$/.exec(value.trim());
    if (!match) return null;
    const speed = Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0"));
    return speed >= 25 && speed <= 400 ? speed : null;
}

function displayTime(seconds) {
    const units = [
        [Math.floor(seconds / 3600), "hora", "horas"],
        [Math.floor(seconds / 60) % 60, "minuto", "minutos"],
        [seconds % 60, "segundo", "segundos"],
    ];
    const parts = units.filter(([amount]) => amount).map(
        ([amount, singular, plural]) => amount + " " + (amount === 1 ? singular : plural),
    );
    return parts.length > 1 ? parts.slice(0, -1).join(", ") + " e " + parts[parts.length - 1] : parts[0];
}

function readField(value, initial) {
    if (typeof value !== "string") return { raw: initial, visible: initial };
    // Keep unsupported pasted characters out of the portable view without analyzing altered input.
    const visible = /^[\x20-\x7E\u00A0]{0,48}$/.test(value) ? value : "";
    return { raw: value.length <= 48 ? value : "", visible };
}

export function render(input) {
    const values = input?.values;
    const duration = readField(values?.duration, "");
    const speed = readField(values?.speed, "1,5");
    const controls = [
        { id: "duration", kind: "text", label: "Duração em minutos, min:seg ou h:min:seg", value: duration.visible },
        { id: "speed", kind: "text", label: "Velocidade de reprodução, de 0,25 até 4 vezes", value: speed.visible },
        { id: "calculate", kind: "button", label: "Calcular tempo de escuta" },
    ];
    const event = input?.event;
    if (event?.viewId === id && event.controlId === "calculate" && event.type === "activate") {
        const seconds = durationSeconds(duration.raw);
        const hundredths = speedHundredths(speed.raw);
        const label = seconds === null
            ? "Informe uma duração válida. Exemplo: 90 ou 1:30:00."
            : hundredths === null
                ? "Informe uma velocidade de 0,25 até 4. Exemplo: 1,5."
                : "Tempo de escuta: " + displayTime(Math.ceil(seconds * 100 / hundredths)) + ".";
        controls.unshift({ id: "result", kind: "heading", label });
    }
    return { version: 1, id, title, controls };
}
