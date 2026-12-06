"use strict";

const data = JSON.parse(document.querySelector("#dashboard-data").textContent);
const stage = document.querySelector("#stage");
const slide = document.querySelector("#slide");
const title = document.querySelector("#page-title");
const note = document.querySelector("#page-note");
const dateLabel = document.querySelector("#frame-date");
const countdown = document.querySelector("#countdown");
const timerCaption = document.querySelector("#timer-caption");
const nav = document.querySelector("#navigation");
const dateFormat = new Intl.DateTimeFormat("en-SG", {
    weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC"
});
const parseDate = day => new Date(day + "T00:00:00Z");

const plotConfig = {displayModeBar: false, responsive: true, scrollZoom: false, doubleClick: false};
let playing = true;
let activePage = 0;
let generation = 0;
let request = 0;
let plots = [];
let resizeObserver;
let metricValues = [];
let emptyNotes = [];
let currentFrame = -1;
let aboutView = "summary";

function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function button(label, callback) {
    const node = element("button", "", label);
    node.type = "button";
    node.addEventListener("click", callback);
    return node;
}

const pageButtons = data.pages.map((page, index) => {
    const link = button(page.label, () => {
        setPlaying(false);
        showPage(index);
    });
    nav.append(link);
    return link;
});
const rotation = button("", () => {
    setPlaying(!playing);
    if (playing) showPage(activePage);
});
const rotationVerb = element("span", "", "Pause");
rotation.append(rotationVerb, element("span", "rotation-suffix", " rotation"));
rotation.id = "rotation";
rotation.setAttribute("aria-label", "Pause rotation");
nav.append(rotation);

function setTimer(seconds) {
    const label = playing ? "Next page" : "Rotation paused";
    const value = playing ? seconds + "s" : "—";
    if (countdown.textContent !== value) countdown.textContent = value;
    if (timerCaption.textContent !== label) timerCaption.textContent = label;
    countdown.parentElement.setAttribute("aria-label", playing ? seconds + " seconds until the next page" : label);
}

function setPlaying(active) {
    playing = active;
    const action = active ? "Pause" : "Resume";
    rotationVerb.textContent = action;
    rotation.setAttribute("aria-label", action + " rotation");
    if (!active) setTimer(0);
}

function buildMetrics(metrics) {
    const row = element("div", "metrics");
    const values = metrics.map(([label, value]) => {
        const card = element("div", "metric");
        const output = element("strong", "metric-value", value);
        card.append(element("span", "metric-name", label), output);
        row.append(card);
        return output;
    });
    return {row, values};
}

function layoutFor(panel, host) {
    const compact = host.clientWidth < 475;
    const axis = {gridcolor: "#2a3c55", zeroline: false, fixedrange: true, automargin: true};
    return {
        template: "none", autosize: true,
        paper_bgcolor: "#111e32", plot_bgcolor: "#111e32",
        font: {family: "system-ui, sans-serif", size: compact ? 11 : 13, color: "#acc0d9"},
        hoverlabel: {bgcolor: "#192b44", font: {color: "#edf4ff"}},
        margin: {l: 7, r: compact ? 12 : 19, t: 12, b: panel.layout.showlegend ? (compact ? 58 : 49) : 29},
        legend: {orientation: "h", yanchor: "top", y: compact ? -0.19 : -0.12, x: 0},
        showlegend: false,
        ...panel.layout,
        xaxis: {...axis, showgrid: !panel.vertical, ...panel.layout.xaxis},
        yaxis: {...axis, showgrid: panel.vertical, ...panel.layout.yaxis},
    };
}

function buildPlots(page) {
    const section = element("section", "operation");
    const metrics = page.frames[0].metrics;
    metricValues = [];
    if (metrics.length) {
        const cells = buildMetrics(metrics);
        metricValues = cells.values;
        section.append(cells.row);
    } else {
        section.classList.add("no-metrics");
    }
    const panels = element("div", page.panels.length === 2 ? "panels two" : "panels");
    emptyNotes = [];
    const created = page.panels.map(panel => {
        const card = element("section", "plot-panel");
        const host = element("div", "plot-host");
        const graph = element("div", "plot");
        graph.setAttribute("aria-label", panel.title);
        const empty = element("p", "empty-note");
        empty.hidden = true;
        emptyNotes.push(empty);
        host.append(graph, empty);
        card.append(element("h2", "", panel.title), host);
        panels.append(card);
        return {graph, host, panel};
    });
    section.append(panels);
    slide.append(section);
    return created;
}

function renderFrame(frame, initialize = false) {
    stage.dataset.date = frame.date;
    dateLabel.dateTime = frame.date;
    dateLabel.textContent = dateFormat.format(parseDate(frame.date));
    metricValues.forEach((node, index) => { node.textContent = frame.metrics[index][1]; });
    emptyNotes.forEach(empty => {
        empty.hidden = !frame.message;
        empty.textContent = frame.message;
    });
    return Promise.all(plots.map(({graph, host, panel}, index) => {
        const layout = layoutFor(panel, host);
        const draw = initialize ? Plotly.newPlot : Plotly.react;
        return draw(graph, frame.charts[index], layout, plotConfig);
    }));
}

function saveCsv(filename, content) {
    const url = URL.createObjectURL(new Blob([content], {type: "text/csv;charset=utf-8"}));
    const link = element("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function populateAudit(container) {
    const audit = data.audit;
    if (!audit) {
        container.append(element("p", "microcopy", "This database excludes the challenge schema."));
        return;
    }
    const stats = buildMetrics(audit.metrics);
    container.append(stats.row);
    const table = element("table", "audit-table");
    const header = table.createTHead().insertRow();
    ["Fact table", "Input", "Valid", "Quarantined"].forEach(label => header.append(element("th", "", label)));
    const body = table.createTBody();
    audit.loads.forEach(row => {
        const line = body.insertRow();
        [row.source_table.replaceAll("_", " "), row.input_rows, row.valid_rows, row.quarantined_rows]
            .forEach(value => line.append(element("td", "", typeof value === "number" ? value.toLocaleString("en-SG") : value)));
    });
    container.append(table);
    const links = element("div", "downloads");
    audit.downloads.forEach(([label, filename, csv]) => links.append(button(label, () => saveCsv(filename, csv))));
    container.append(links);
}

function buildAbout() {
    const fragment = document.querySelector("#about-template").content.cloneNode(true);
    const sections = [...fragment.querySelectorAll(".about-view")];
    const controls = [...fragment.querySelectorAll("[data-about-view]")];
    const summary = sections[0];
    populateAudit(fragment.querySelector("#audit-content"));
    slide.append(fragment);

    function select(view) {
        aboutView = view;
        const main = ["summary", "schema", "formulas"].includes(view);
        summary.dataset.compactView = view === "formulas" ? "formulas" : "schema";
        sections.forEach(section => { section.hidden = section.dataset.view !== (main ? "summary" : view); });
        controls.forEach(control => {
            const target = control.dataset.aboutView;
            const selected = target === view || (main && target === "summary") || (view === "summary" && target === "schema");
            control.setAttribute("aria-pressed", String(selected));
        });
    }

    controls.forEach(control => control.addEventListener("click", () => {
        setPlaying(false);
        select(control.dataset.aboutView);
    }));
    select(aboutView);
}

async function showPage(index) {
    const id = ++generation;
    cancelAnimationFrame(request);
    resizeObserver?.disconnect();
    plots.forEach(({graph}) => Plotly.purge(graph));
    plots = [];
    slide.replaceChildren();
    activePage = index;
    currentFrame = -1;
    const page = data.pages[index];
    const count = page.frames ? page.frames.length : 0;
    const duration = count ? count * data.daySeconds : data.aboutSeconds;
    stage.dataset.page = page.label;
    delete stage.dataset.date;
    title.textContent = page.title;
    note.textContent = page.note || "";
    dateLabel.hidden = count === 0;
    pageButtons.forEach((link, position) => {
        if (position === index) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
    });
    setTimer(duration);

    if (count) {
        plots = buildPlots(page);
        await renderFrame(page.frames[0], true);
        if (id !== generation) return;
        currentFrame = 0;
        resizeObserver = new ResizeObserver(entries => {
            entries.forEach(entry => {
                const item = plots.find(plot => plot.host === entry.target);
                if (item && item.graph.isConnected) Plotly.Plots.resize(item.graph);
            });
        });
        plots.forEach(({host}) => resizeObserver.observe(host));
    } else {
        aboutView = "summary";
        buildAbout();
    }

    const started = performance.now();
    function tick(now) {
        if (id !== generation) return;
        const elapsed = Math.max(0, (now - started) / 1000);
        if (playing && elapsed >= duration) {
            showPage((activePage + 1) % data.pages.length);
            return;
        }
        setTimer(Math.max(1, Math.ceil(duration - elapsed)));
        const frameIndex = count ? Math.min(count - 1, Math.floor(elapsed / data.daySeconds)) : -1;
        if (frameIndex !== currentFrame) {
            currentFrame = frameIndex;
            renderFrame(page.frames[frameIndex]);
        }
        if (playing || frameIndex < count - 1) request = requestAnimationFrame(tick);
    }
    request = requestAnimationFrame(tick);
}

showPage(0);
