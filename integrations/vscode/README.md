# Xyro for VS Code

Chat with Xyro inside VS Code. Xyro works on the folder you have open, asks before risky steps, and lets
you see and undo what it changed.

## Install

1. Xyro must be running on this PC (start it with **Start Xyro.bat** as usual).
2. In a terminal, from this folder:

   ```
   code --install-extension xyro-vscode-0.1.0.vsix
   ```

   (Or in VS Code: Extensions → `...` menu → **Install from VSIX...** and pick the file.)
3. Reload VS Code if it asks.

## Add your key (once)

1. On the Xyro site, open **🔑 API keys** and make a key. Copy it: it's shown only once.
   Choose what the key may do: **Ask me** or **Trusted** let Xyro change files in your project
   (**Refuse** only lets it read).
2. In VS Code press `Ctrl+Shift+P`, run **Xyro: Set API key**, and paste it.

The key is kept in VS Code's password store. It isn't saved in your settings and the chat panel never sees it.

## Use it

- Click the **Xyro** icon in the left bar to open the chat. Pick the model at the top.
- Type and press **Enter** (Shift+Enter for a new line). **Stop** ends a reply early.
- **Ask Xyro:** select some code, right-click, choose **Ask Xyro**. The code goes into the message box with
  its file name and line numbers; add your question and send. With nothing selected it names the file.
- **Approvals and questions** show up as cards in the chat. Deletes and changes to Xyro itself can only be
  approved on the Xyro site.
- **Check changes:** each file Xyro writes in your folder gets a **View diff** button (before vs now).
  A reply that changed files ends with **Undo these changes**.
- **New chat** (top of the panel) starts fresh. Each folder remembers its own chat.

If Xyro runs somewhere other than `http://127.0.0.1:8800`, change **Xyro: Site Url** in VS Code's settings.

## For developers

```
npm install
npm test          # builds, then runs the unit tests
npm run package   # makes xyro-vscode-<version>.vsix
```
