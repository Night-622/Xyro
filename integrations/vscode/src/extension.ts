// Xyro for VS Code: the chat panel, commands, status bar and diffs.
// The API key lives only in VS Code's SecretStorage and in this process: it is never sent to the panel,
// never written to settings, and never logged.
import * as path from "path";
import * as vscode from "vscode";
import { XyroClient, type XyroModel } from "./client";
import { ChatController, type Persisted } from "./controller";
import { makeNonce, panelHtml } from "./html";
import { askMessage, selectionLines } from "./message";

const SECRET = "xyro.apiKey";
const CHAT_STATE = "xyro.chat";      // workspaceState: this folder's chat (id and what the panel shows)
const MODEL_STATE = "xyro.model";    // globalState: the model picked last
const BEFORE_SCHEME = "xyro-before";

function siteUrl(): string {
  return vscode.workspace.getConfiguration("xyro").get<string>("siteUrl") || "http://127.0.0.1:8800";
}

class XyroExtension implements vscode.WebviewViewProvider, vscode.TextDocumentContentProvider {
  private key: string | undefined;
  private view: vscode.WebviewView | undefined;
  private ready = false;
  private pendingInput: { text: string; append: boolean } | null = null;
  private models: XyroModel[] = [];
  private modelError = "";
  private readonly before = new Map<string, string>();
  private readonly status: vscode.StatusBarItem;
  readonly chat: ChatController;

  constructor(private readonly ctx: vscode.ExtensionContext) {
    this.status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
    this.status.command = "workbench.view.extension.xyro";
    this.status.show();
    ctx.subscriptions.push(this.status);
    const project = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? null;
    this.chat = new ChatController({
      post: (msg) => { this.post(msg); this.updateStatus(); },
      persist: (data) => { void ctx.workspaceState.update(CHAT_STATE, data); },
      busyChanged: (busy) => { void vscode.commands.executeCommand("setContext", "xyro.busy", busy); this.updateStatus(); },
    }, () => (this.key ? new XyroClient(siteUrl(), this.key) : null), project, ctx.workspaceState.get<Persisted>(CHAT_STATE));
  }

  async init(): Promise<void> {
    this.key = await this.ctx.secrets.get(SECRET);
    this.updateStatus();
    await this.loadModels();
  }

  async keyChanged(): Promise<void> {
    this.key = await this.ctx.secrets.get(SECRET);
    this.post({ type: "hasKey", value: !!this.key });
    await this.loadModels();
  }

  // --- models -------------------------------------------------------------------------------
  async loadModels(): Promise<void> {
    if (!this.key) {
      this.models = [];
      this.modelError = "";
    } else {
      try {
        this.models = await new XyroClient(siteUrl(), this.key).models();
        this.modelError = this.models.length ? "" : "No models are ready in Xyro yet.";
      } catch (e: any) {
        this.models = [];
        this.modelError = String(e?.message ?? e);
      }
    }
    this.postModels();
    this.updateStatus();
  }

  private selectedModel(): XyroModel | undefined {
    const id = this.ctx.globalState.get<string>(MODEL_STATE);
    return this.models.find((m) => m.id === id) ?? this.models.find((m) => m.id === "xyro") ?? this.models[0];
  }

  private postModels(): void {
    this.post({ type: "models", models: this.models, selected: this.selectedModel()?.id ?? "", error: this.modelError });
  }

  // --- status bar ---------------------------------------------------------------------------
  private updateStatus(): void {
    const s = this.status;
    if (!this.key) {
      s.text = "$(key) Xyro: set API key";
      s.tooltip = "Xyro needs your API key. Click to add it.";
      s.command = "xyro.setApiKey";
      return;
    }
    s.command = "workbench.view.extension.xyro";
    const name = this.selectedModel()?.display ?? "Xyro";
    if (this.chat.state.busy) {
      const p = this.chat.state.progress || "Working…";
      s.text = `$(loading~spin) ${name}: ${p.length > 48 ? p.slice(0, 47) + "…" : p}`;
      s.tooltip = `${name} is answering. Click to open the chat.`;
    } else if (this.modelError) {
      s.text = "$(debug-disconnect) Xyro: not reachable";
      s.tooltip = this.modelError;
    } else {
      s.text = `$(comment-discussion) ${name}`;
      s.tooltip = `${name} is ready. Click to open the chat.`;
    }
  }

  // --- the panel ----------------------------------------------------------------------------
  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    this.ready = false;
    const media = vscode.Uri.joinPath(this.ctx.extensionUri, "media");
    const script = vscode.Uri.joinPath(this.ctx.extensionUri, "out", "webview");
    view.webview.options = { enableScripts: true, localResourceRoots: [media, script] };
    view.webview.html = panelHtml({
      nonce: makeNonce(),
      cspSource: view.webview.cspSource,
      scriptUri: view.webview.asWebviewUri(vscode.Uri.joinPath(script, "main.js")).toString(),
      styleUri: view.webview.asWebviewUri(vscode.Uri.joinPath(media, "panel.css")).toString(),
    });
    view.webview.onDidReceiveMessage((m) => this.onMessage(m), undefined, this.ctx.subscriptions);
    view.onDidDispose(() => { this.view = undefined; this.ready = false; });
  }

  private post(msg: unknown): void {
    if (this.view && this.ready) void this.view.webview.postMessage(msg);
  }

  private async onMessage(m: any): Promise<void> {
    if (!m || typeof m.type !== "string") return;
    switch (m.type) {
      case "ready":
        this.ready = true;
        this.post({ type: "hasKey", value: !!this.key });
        this.postModels();
        this.chat.sync(true);
        if (this.pendingInput) { this.post({ type: "setInput", ...this.pendingInput }); this.pendingInput = null; }
        if (!this.models.length && this.key) void this.loadModels();
        break;
      case "send": {
        if (this.key && !this.models.length) await this.loadModels();
        const model = this.selectedModel();
        await this.chat.send(String(m.text ?? ""), model ? { id: model.id, display: model.display } : { id: "", display: "Xyro" });
        break;
      }
      case "stop": await this.chat.stop(); break;
      case "newChat": this.chat.newChat(); break;
      case "pickModel":
        await this.ctx.globalState.update(MODEL_STATE, String(m.id));
        this.updateStatus();
        break;
      case "approve": await this.chat.approve(String(m.id), !!m.approved); break;
      case "answer":
        await this.chat.answer(String(m.id), Array.isArray(m.answers) ? m.answers.map(String) : [], String(m.other ?? ""));
        break;
      case "undo": await this.chat.undo(Number(m.turn)); break;
      case "diff": await this.showDiff(Number(m.index)); break;
      case "openFile":
        if (typeof m.path === "string" && path.isAbsolute(m.path)) {
          await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(m.path));
        }
        break;
      case "openLink":
        if (typeof m.href === "string" && /^(https?:\/\/|mailto:)/i.test(m.href)) {
          await vscode.env.openExternal(vscode.Uri.parse(m.href));
        }
        break;
      case "copy": await vscode.env.clipboard.writeText(String(m.text ?? "")); break;
      case "setKey": await vscode.commands.executeCommand("xyro.setApiKey"); break;
    }
  }

  async reveal(): Promise<void> {
    await vscode.commands.executeCommand("workbench.view.extension.xyro");
    await vscode.commands.executeCommand("xyro.chat.focus");
  }

  async putInBox(text: string): Promise<void> {
    if (this.view && this.ready) this.post({ type: "setInput", text, append: true });
    else this.pendingInput = { text, append: true };
    await this.reveal();
  }

  // --- diffs --------------------------------------------------------------------------------
  provideTextDocumentContent(uri: vscode.Uri): string {
    return this.before.get(uri.query) ?? "";
  }

  private async showDiff(index: number): Promise<void> {
    const it = this.chat.state.items[index];
    if (!it || it.kind !== "tool" || !it.canDiff || !it.diffPath || !it.diffSession || !this.key) return;
    const file = it.diffPath;
    let original: { existed: boolean; text: string };
    try {
      original = await new XyroClient(siteUrl(), this.key).original(it.diffSession, it.diffTurn, file);
    } catch (e: any) {
      void vscode.window.showWarningMessage(`Xyro: can't show this change. ${e?.message ?? e}`);
      return;
    }
    const id = `${it.diffSession}/${it.diffTurn}/${file}`;
    this.before.set(id, original.text);
    const name = path.basename(file);
    const left = vscode.Uri.from({ scheme: BEFORE_SCHEME, path: "/" + name, query: id });
    const right = vscode.Uri.file(file);
    try {
      await vscode.workspace.fs.stat(right);
    } catch {
      void vscode.window.showInformationMessage(`Xyro: ${name} isn't there any more (moved, deleted or undone).`);
      return;
    }
    const title = original.existed ? `${name}: before Xyro ↔ now` : `${name}: new file from Xyro`;
    await vscode.commands.executeCommand("vscode.diff", left, right, title);
  }
}

export function activate(ctx: vscode.ExtensionContext): void {
  const x = new XyroExtension(ctx);
  ctx.subscriptions.push(
    vscode.window.registerWebviewViewProvider("xyro.chat", x, { webviewOptions: { retainContextWhenHidden: true } }),
    vscode.workspace.registerTextDocumentContentProvider(BEFORE_SCHEME, x),
    ctx.secrets.onDidChange((e) => { if (e.key === SECRET) void x.keyChanged(); }),
    vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration("xyro.siteUrl")) void x.loadModels(); }),

    vscode.commands.registerCommand("xyro.setApiKey", async () => {
      const value = await vscode.window.showInputBox({
        title: "Xyro: Set API key",
        prompt: "Paste your Xyro API key. Make one on the Xyro site, under API keys (it is shown only once).",
        placeHolder: "xyro_…",
        password: true,
        ignoreFocusOut: true,
        validateInput: (v) => (!v.trim() || v.trim().startsWith("xyro_") ? null : "Xyro API keys start with xyro_"),
      });
      if (!value?.trim()) return;
      await ctx.secrets.store(SECRET, value.trim());
      void vscode.window.showInformationMessage("Xyro: API key saved.");
    }),

    vscode.commands.registerCommand("xyro.askAboutSelection", async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor) {
        void vscode.window.showInformationMessage("Xyro: open a file first, then pick the code to ask about.");
        return;
      }
      const doc = editor.document;
      const inFolder = !!vscode.workspace.getWorkspaceFolder(doc.uri);
      const where = inFolder ? vscode.workspace.asRelativePath(doc.uri, false) : doc.uri.fsPath;
      const sel = editor.selection;
      const lines = selectionLines(sel.start, sel.end);
      await x.putInBox(askMessage({ path: where, languageId: doc.languageId,
                                    text: sel.isEmpty ? "" : doc.getText(sel), ...lines }));
    }),

    vscode.commands.registerCommand("xyro.newChat", () => x.chat.newChat()),
    vscode.commands.registerCommand("xyro.stop", () => x.chat.stop()),
  );
  void vscode.commands.executeCommand("setContext", "xyro.busy", false);
  void x.init();
}

export function deactivate(): void {}
