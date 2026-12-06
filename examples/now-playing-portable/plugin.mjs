function displayText(value) {
    if (typeof value !== "string") return "";
    const parts = Array.from(value.slice(0, 256).replace(
        /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/gu, " ",
    ).trim());
    let result = "";
    for (const character of parts) {
        if (result.length + character.length > 110) break;
        result += character;
    }
    return result;
}

export function render(input) {
    const playback = input?.playback;
    const title = displayText(playback?.title);
    const artist = displayText(playback?.artist);
    const controls = [{ id: "heading", kind: "heading", label: "Faixa atual" }];
    if (title || artist) {
        controls.push({ id: "track", kind: "label", label: `Faixa: ${title || "sem título"}` });
        if (artist) controls.push({ id: "artist", kind: "label", label: `Artista: ${artist}` });
        controls.push({
            id: "state", kind: "label",
            label: playback.playing === true ? "Em reprodução" : "Reprodução pausada ou parada",
        });
    } else {
        controls.push({ id: "empty", kind: "label", label: "Nenhuma faixa disponível." });
    }
    controls.push({ id: "refresh", kind: "button", label: "Atualizar faixa atual" });
    return { version: 1, id: "now-playing", title: "Faixa atual", controls };
}
