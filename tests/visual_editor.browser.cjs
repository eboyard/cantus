/* Test du composant dans Chromium : npm install --no-save playwright,
   npx playwright install chromium, puis node tests/visual_editor.browser.cjs.
   CANTUS_BROWSER_PATH permet d'utiliser un Chromium déjà installé. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {execFileSync} = require("node:child_process");
const {chromium} = require("playwright");
const {expect} = require("playwright/test");

(async () => {
  const root = path.resolve(__dirname, "..");
  const python = process.env.CANTUS_PYTHON || path.join(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
  const args = JSON.parse(execFileSync(python, ["-c", [
    "import json",
    "from pathlib import Path",
    "from scripts.visual_editor import split_sections, section_order",
    "from scripts.lyrics_format import lyrics_html",
    "text = Path('chants/psaume_112.md').read_text(encoding='utf-8')",
    "print(json.dumps(dict(sections=[dict(id=str(i), label=s.label.replace('Couplet', 'Strophe'), html=lyrics_html(s.text)) for i,s in enumerate(split_sections(text))], order=section_order(text))))",
  ].join("\n")], {cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"]}));
  const browser = await chromium.launch({headless: true, executablePath: process.env.CANTUS_BROWSER_PATH || undefined});
  try {
    const page = await browser.newPage({viewport: {width: 1100, height: 1000}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.setContent('<iframe title="Éditeur" style="width:100%;height:940px;border:0"></iframe>');
    await page.evaluate(() => {
      window.values = [];
      window.addEventListener("message", event => {
        if (event.data.type === "streamlit:setComponentValue") window.values.push(event.data.value);
      });
    });
    const frame = page.frames()[1];
    await frame.setContent(fs.readFileSync(path.join(root, "scripts/visual_editor/index.html"), "utf8"));
    const render = () => frame.evaluate(args => window.dispatchEvent(new MessageEvent("message", {
      source: window.parent, data: {type: "streamlit:render", args},
    })), args);
    await render();
    const first = frame.getByRole("textbox", {name: "Strophe 1", exact: true});
    assert.equal(await frame.getByRole("textbox").count(), 5);
    const original = await first.innerHTML();
    const selectLetter = () => frame.evaluate(() => {
      const editor = document.querySelector(".lyrics"); editor.focus();
      const range = document.createRange(); range.setStart(editor.firstChild, 3); range.setEnd(editor.firstChild, 4);
      const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
    });
    await selectLetter();
    await frame.locator("#underline").click();
    assert.match(await first.innerHTML(), /<u>e<\/u>/);
    assert.equal(await frame.evaluate(() => window.getSelection().toString()), "e");
    await render();
    assert.match(await first.innerHTML(), /<u>e<\/u>/);
    assert.equal(await frame.evaluate(() => window.getSelection().toString()), "e");
    await frame.locator("#undo").click();
    assert.equal(await first.innerHTML(), original);
    await frame.locator("#redo").click();
    assert.match(await first.innerHTML(), /<u>e<\/u>/);
    await frame.locator("#larger").click();
    assert.equal(await frame.locator("#size").textContent(), "26 px");

    await frame.locator("#arrangement summary").click();
    await frame.getByRole("button", {name: "Descendre Strophe 1, passage 1", exact: true}).click();
    await frame.locator("#preview-panel summary").click();
    await frame.locator("#preview .preview").first().waitFor();
    assert.equal(await frame.locator("#preview .preview").count(), 5);
    assert.equal(await frame.locator("#preview h4").first().textContent(), "Strophe 2");
    await frame.locator("#preview-mode").selectOption("projection");
    assert.equal(await frame.locator(".projection").count(), 1);
    assert.equal(await frame.locator("#position").textContent(), "1 / 5");
    await frame.locator("#next").click();
    assert.equal(await frame.locator("#position").textContent(), "2 / 5");
    await frame.locator("#undo").click();
    await frame.locator("#save").click();
    await page.waitForFunction(() => window.values.at(-1)?.action === "save");
    assert.deepEqual(await page.evaluate(() => window.values.at(-1).order), args.order);

    // Collage : les balises et directives restent du texte, sans HTML exécutable.
    await first.focus();
    await frame.evaluate(() => {
      const clipboardData = new DataTransfer(); clipboardData.setData("text/plain", '<img src=x onerror=alert(1)>\n<!-- refrain -->');
      document.querySelector(".lyrics").dispatchEvent(new ClipboardEvent("paste", {clipboardData, bubbles: true, cancelable: true}));
    });
    assert.equal(await first.locator("img").count(), 0);
    assert.match(await first.innerText(), /<!-- refrain -->/);
    await first.press("End");
    await first.pressSequentially(" FIN");
    await frame.locator("#save").click();
    await page.waitForFunction(() => window.values.at(-1)?.action === "save" && window.values.at(-1).changes["0"].includes("FIN"));

    // Ajout, annulation et rétablissement de cartes, sans réutiliser les identifiants.
    await frame.getByRole("button", {name: "Ajouter une strophe", exact: true}).click();
    await expect(frame.getByRole("textbox")).toHaveCount(6);
    await expect(frame.getByRole("textbox", {name: "Strophe 6", exact: true})).toBeFocused();
    await frame.locator("#save").click();
    await expect(frame.locator("#status")).toContainText("Saisissez les paroles de strophe 6");
    await frame.locator("#undo").click();
    await expect(frame.getByRole("textbox")).toHaveCount(5);
    await frame.locator("#redo").click();
    const sixth = frame.getByRole("textbox", {name: "Strophe 6", exact: true});
    await sixth.fill("Nouvelle strophe");
    await sixth.press(process.platform === "darwin" ? "Meta+a" : "Control+a");
    await frame.locator("#bold").click();
    await render();
    await expect(sixth).toHaveText("Nouvelle strophe");
    assert.match(await sixth.innerHTML(), /<b>Nouvelle strophe<\/b>/);
    await frame.getByRole("button", {name: "Ajouter une strophe", exact: true}).click();
    await expect(frame.getByRole("textbox")).toHaveCount(7);
    await frame.locator("#undo").click();
    await expect(frame.getByRole("textbox")).toHaveCount(6);
    await frame.getByRole("button", {name: "Ajouter une strophe", exact: true}).click();
    await frame.getByRole("textbox", {name: "Strophe 7", exact: true}).fill("Autre strophe");
    await frame.getByRole("button", {name: "Monter Strophe 6, passage 6", exact: true}).click();
    await frame.locator("#preview-mode").selectOption("sheet");
    await expect(frame.locator("#preview .preview")).toHaveCount(7);
    await expect(frame.locator("#preview h4").nth(4)).toHaveText("Strophe 6");
    await frame.locator("#save").click();
    await page.waitForFunction(() => window.values.at(-1)?.action === "save" && window.values.at(-1).additions.length === 2);
    const added = await page.evaluate(() => window.values.at(-1));
    assert.deepEqual(added.additions.map(part => part.id), ["new-1", "new-3"]);
    assert.deepEqual(added.order, ["0", "1", "2", "3", "new-1", "4", "new-3"]);
    assert.match(added.additions[0].html, /<b>Nouvelle strophe<\/b>/);

    await page.setViewportSize({width: 390, height: 844});
    await page.locator("iframe").evaluate(el => { el.style.height = "2000px"; });
    assert.equal(await frame.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    assert.deepEqual(errors, []);
    console.log("OK — psaume 112 : sélection, styles, zoom, annulation, ajout de strophes, ordre, aperçu, collage, dernière frappe et écran étroit.");

    // Facultatif : intégration avec le serveur Streamlit de tests/fixtures/visual_editor_app.py.
    for (let attempt = 0; process.env.CANTUS_EDITOR_TEST_URL && attempt < Number(process.env.CANTUS_EDITOR_TEST_REPEATS || 1); attempt++) {
      const local = path.join(root, "temp/visual-editor-browser/psaume_112.md");
      fs.mkdirSync(path.dirname(local), {recursive: true});
      fs.copyFileSync(path.join(root, "chants/psaume_112.md"), local);
      const app = await browser.newPage({viewport: {width: 1280, height: 1100}});
      await app.goto(process.env.CANTUS_EDITOR_TEST_URL);
      await app.getByRole("combobox", {name: "Choisir un chant à consulter"}).click();
      await app.getByRole("option", {name: "Psaume 112", exact: true}).click();
      await app.getByRole("button", {name: "Modifier", exact: true}).click();
      const visual = app.frameLocator("iframe");
      await expect(visual.getByRole("textbox")).toHaveCount(5);
      await app.getByText("Informations du chant", {exact: true}).click();
      await app.getByRole("textbox", {name: "Titre du chant", exact: true}).fill("Psaume 112 — Essai visuel");
      await visual.getByRole("textbox", {name: "Strophe 1", exact: true}).fill("Texte de travail");
      await visual.getByRole("button", {name: "Ajouter une strophe", exact: true}).click();
      await visual.getByRole("textbox", {name: "Strophe 6", exact: true}).fill("Une nouvelle strophe à conserver");
      await app.getByText("Source Markdown", {exact: true}).click();
      const source = app.getByRole("textbox", {name: "Contenu Markdown", exact: true});
      await expect(source).toContainText("Texte de travail");
      const markdown = await source.inputValue();
      assert.match(markdown, /titre: Psaume 112 — Essai visuel/);
      assert.match(markdown, /couplet: C6 -->\nUne nouvelle strophe à conserver/);
      await source.fill(markdown.replace("Texte de travail", "Texte depuis la source"));
      await app.getByText("Éditeur visuel", {exact: true}).click();
      await expect(visual.getByRole("textbox", {name: "Strophe 1", exact: true})).toHaveText("Texte depuis la source");
      await expect(visual.getByRole("textbox", {name: "Strophe 6", exact: true})).toHaveText("Une nouvelle strophe à conserver");
      await app.getByRole("textbox", {name: "Code de publication", exact: true}).fill("test-only");
      await visual.getByRole("textbox", {name: "Strophe 1", exact: true}).press("End");
      await visual.getByRole("textbox", {name: "Strophe 1", exact: true}).pressSequentially(" FIN");
      await visual.getByRole("button", {name: "Enregistrer", exact: true}).click();
      await expect(app.getByText("Le chant a été enregistré sur GitHub.", {exact: true})).toBeVisible();
      const saved = fs.readFileSync(local, "utf8");
      assert.match(saved, /titre: Psaume 112 — Essai visuel/);
      assert.match(saved, /Texte depuis la source FIN/);
      assert.equal(saved.split("<!-- couplet:").length - 1, 6);
      assert.match(saved, /couplet: C6 -->\r?\nUne nouvelle strophe à conserver/);
      console.log("OK — intégration Streamlit : informations, aller-retour visuel/source et enregistrement simulé de la dernière frappe.");
      await app.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
