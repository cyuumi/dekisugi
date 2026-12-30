"""Dekisugi module: common/theme.py."""



CSS = """
*:focus { outline-width: 0px; outline-style: none; outline-color: transparent; }
window.dekisugi-desktop-win.csd,
dialog.csd,
dialog.csd.morandi-dialog,
dialog.csd.msgbox-dialog {
    background-color: #ECEAE4;
    background-image: none;
    border-radius: 0px 0px 8px 8px;
}
window.dekisugi-desktop-win.csd > decoration,
dialog.csd > decoration {
    background-color: transparent;
    background-image: none;
    border-radius: 8px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.22), 0 0 0 1px rgba(32, 28, 48, 0.16);
    transition: none;
}
window.dekisugi-desktop-win.csd:backdrop > decoration,
dialog.csd:backdrop > decoration {
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.11), 0 0 0 1px rgba(32, 28, 48, 0.11);
    transition: none;
}
window.dekisugi-desktop-win .game-mode-wrapper,
window.dekisugi-desktop-win scrolledwindow,
window.dekisugi-desktop-win viewport,
dialog.csd .dialog-vbox,
dialog.csd .dialog-action-box,
dialog.csd .dialog-action-area,
dialog.csd.morandi-dialog .dialog-vbox,
dialog.csd.msgbox-dialog .dialog-vbox,
dialog.csd .msgbox-footer {
    background-color: transparent;
}
window.dekisugi-desktop-win .nav-rail-box {
    border-radius: 0px 0px 0px 8px;
}
headerbar, headerbar:backdrop,
headerbar.titlebar, headerbar.titlebar:backdrop,
.titlebar, .titlebar:backdrop {
    background-color: #ECEAE4;
    background-image: none;
    color: #2D3339;
    border: none;
    border-bottom: none;
    border-bottom-width: 0px;
    border-bottom-color: transparent;
    box-shadow: none;
    min-height: 30px;
    padding: 0px 4px;
}
headerbar.dekisugi-titlebar,
headerbar.dekisugi-titlebar.titlebar,
headerbar.dekisugi-titlebar:backdrop,
headerbar.dekisugi-titlebar.titlebar:backdrop {
    background-color: #ECEAE4;
    background-image: none;
    color: #22272D;
    border: none;
    border-bottom: none;
    border-bottom-width: 0px;
    border-bottom-color: transparent;
    border-radius: 8px 8px 0px 0px;
    box-shadow: none;
    min-height: 30px;
    padding: 0px 0px 0px 10px;
    margin: 0px;
}
headerbar.dekisugi-titlebar.has-close-btn,
headerbar.dekisugi-titlebar.titlebar.has-close-btn,
headerbar.dekisugi-titlebar.has-close-btn:backdrop,
headerbar.dekisugi-titlebar.titlebar.has-close-btn:backdrop {
    border-radius: 8px 16px 0px 0px;
}
headerbar.dekisugi-titlebar .dekisugi-titlebar-label {
    font-size: 12px;
    font-weight: 500;
    color: #22272D;
}
headerbar.dekisugi-titlebar:backdrop .dekisugi-titlebar-label {
    color: #636A72;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn,
headerbar.dekisugi-titlebar button.win-ctrl-btn:backdrop {
    min-width: 40px;
    min-height: 30px;
    padding: 0px;
    margin: 0px;
    border: none;
    border-radius: 0px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    transition: background-color 100ms ease;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn:hover {
    background-color: #DFDDD5;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn:active {
    background-color: #D5D2C8;
}
headerbar.dekisugi-titlebar button.win-ctrl-close,
headerbar.dekisugi-titlebar button.win-ctrl-close:backdrop {
    background-color: #ECEAE4;
    border-radius: 0px 8px 0px 0px;
}
headerbar.dekisugi-titlebar button.win-ctrl-close:hover,
headerbar.dekisugi-titlebar button.win-ctrl-close:hover:backdrop {
    background-color: #923D4D;
    color: #FFFFFF;
}
headerbar.dekisugi-titlebar button.win-ctrl-close:active,
headerbar.dekisugi-titlebar button.win-ctrl-close:active:backdrop {
    background-color: #7D3241;
    color: #FFFFFF;
}
window.csd.maximized,
dialog.csd.maximized,
window.csd.maximized > decoration,
dialog.csd.maximized > decoration,
window.csd.maximized .nav-rail-box,
dialog.csd.maximized .custom-dlg-footer,
window.csd.maximized headerbar.dekisugi-titlebar,
dialog.csd.maximized headerbar.dekisugi-titlebar,
window.csd.maximized headerbar.dekisugi-titlebar.titlebar,
dialog.csd.maximized headerbar.dekisugi-titlebar.titlebar,
window.csd.maximized headerbar.dekisugi-titlebar.has-close-btn,
dialog.csd.maximized headerbar.dekisugi-titlebar.has-close-btn,
window.csd.maximized headerbar.dekisugi-titlebar.titlebar.has-close-btn,
dialog.csd.maximized headerbar.dekisugi-titlebar.titlebar.has-close-btn,
window.csd.maximized headerbar.dekisugi-titlebar.has-close-btn:backdrop,
dialog.csd.maximized headerbar.dekisugi-titlebar.has-close-btn:backdrop,
window.csd.maximized headerbar.dekisugi-titlebar.titlebar.has-close-btn:backdrop,
dialog.csd.maximized headerbar.dekisugi-titlebar.titlebar.has-close-btn:backdrop,
window.csd.maximized headerbar.dekisugi-titlebar button.win-ctrl-close,
dialog.csd.maximized headerbar.dekisugi-titlebar button.win-ctrl-close {
    border-radius: 0px;
}
window.csd > decoration {
    background-color: transparent;
    background-image: none;
    border-radius: 8px;
    color: #2D3339;
}
headerbar button.titlebutton, .titlebar button.titlebutton {
    border-radius: 6px;
    border: none;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    transition: all 120ms ease;
}
headerbar button.titlebutton.close:hover, .titlebar button.titlebutton.close:hover {
    background-color: #923D4D;
    color: #FFFFFF;
}
headerbar button.titlebutton.close:hover image, .titlebar button.titlebutton.close:hover image {
    color: #FFFFFF;
}
headerbar label, headerbar label.title {
    color: #22272D;
}
headerbar label.title {
    font-size: 12px;
    font-weight: 500;
}

/* 全局底色（避免 Breeze-Dark 覆盖） */
window, dialog, .dialog-vbox, .game-mode-wrapper {
    background-color: #ECEAE4;
    background-image: none;
}
* {
    font-family: "Noto Sans", "Noto Sans CJK SC", "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12px;
    color: #22272D;
    text-shadow: none;
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}
button, button:hover, button:active, button:focus, button:checked, button:backdrop, button:disabled,
image, button image, button:hover image, button:active image, button:focus image, button:checked image, button:backdrop image, button:disabled image {
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}
/* 弹窗与气泡背景 */
popover, popover > *, messagedialog, messagedialog > * {
    background-color: #FAF8F5;
    color: #22272D;
}

/* Tooltip */
tooltip,
tooltip.background,
tooltip.csd,
tooltip window,
window.background.tooltip,
.tooltip {
    background-color: #FAF8F5;
    background-image: none;
    color: #22272D;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    padding: 6px 10px;
}
tooltip.csd > decoration {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
}
tooltip * {
    background-color: transparent;
    color: #22272D;
}
tooltip label {
    background-color: transparent;
    color: #22272D;
    font-size: 11px;
    padding: 2px 4px;
}

/* 胶囊开关 */
switch, switch:focus, switch slider, switch:focus slider {
    outline: none;
    outline-width: 0px;
    outline-style: none;
    outline-color: transparent;
    -gtk-outline-radius: 0px;
}
switch {
    background-color: #D2CEC2;
    border-radius: 12px;
    min-width: 38px;
    min-height: 20px;
    border: 1px solid #CEC9BD;
    font-size: 0;
    color: transparent;
    -gtk-icon-source: none;
    transition: all 150ms ease;
}
switch:checked {
    background-color: #923D4D;
    border-color: #7D3241;
}
switch image {
    -gtk-icon-source: none;
    color: transparent;
}
switch slider {
    background-color: #FFFFFF;
    border-radius: 10px;
    min-width: 16px;
    min-height: 16px;
    margin: 1px;
    border: 1px solid #D2CEC2;
    box-shadow: 0 1px 2px rgba(0,0,0,0.15);
    font-size: 0;
    color: transparent;
    -gtk-icon-source: none;
    transition: all 150ms ease;
}
switch slider:active {
    background-color: #FAF8F5;
}

button label {
    margin-bottom: 0px;
}

/* 主按钮 */
button.btn-primary {
    background-image: none;
    background-color: #465463;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-primary label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-primary image {
    color: #FFFFFF;
}
button.btn-primary:hover {
    background-image: none;
    background-color: #3A4755;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-primary:hover label, button.btn-primary:hover image {
    color: #FFFFFF;
}
button.btn-primary:active {
    background-image: none;
    background-color: #3A4755;
    border-color: #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-primary:active label, button.btn-primary:active image {
    color: #FFFFFF;
}

/* 危险按钮 */
button.btn-danger {
    background-image: none;
    background-color: #923D4D;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-danger label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-danger image {
    color: #FFFFFF;
}
button.btn-danger:hover {
    background-image: none;
    background-color: #7D3241;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-danger:hover label, button.btn-danger:hover image {
    color: #FFFFFF;
}
button.btn-danger:active {
    background-image: none;
    background-color: #7D3241;
    border-color: #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-danger:active label, button.btn-danger:active image {
    color: #FFFFFF;
}

/* 线框按钮 */
button.btn-outline {
    background-image: none;
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
    -gtk-icon-shadow: none;
}
button.btn-outline label {
    color: #465463;
    font-size: 12px;
    font-weight: bold;
}
button.btn-outline image {
    color: #465463;
}
button.btn-outline:hover { 
    background-image: none;
    background-color: #E3E0D6;
    border-color: #B2ADA0;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-outline:hover label, button.btn-outline:hover image {
    color: #3A4755;
}
button.btn-outline:active {
    background-image: none;
    background-color: #E3E0D6;
    border: 1px solid #C8C4B8;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-outline:active label, button.btn-outline:active image {
    color: #2C3640;
}

/* 深色线框按钮 */
button.btn-outline-dark {
    background-image: none;
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
    -gtk-icon-shadow: none;
}
button.btn-outline-dark label, button.btn-outline-dark image {
    color: #2D3339;
    font-size: 12px;
    font-weight: bold;
}
button.btn-outline-dark:hover { 
    background-image: none;
    background-color: #E3E0D6;
    border-color: #B2ADA0;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-outline-dark:hover label, button.btn-outline-dark:hover image {
    color: #1E2328;
}
button.btn-outline-dark:active {
    background-image: none;
    background-color: #E3E0D6;
    border: 1px solid #C8C4B8;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
    padding: 2px 12px;
}
button.btn-outline-dark:active label, button.btn-outline-dark:active image {
    color: #161A1D;
}

/* 警告按钮 */
button.btn-warning {
    background-image: none;
    background-color: #B87B3B;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-warning label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-warning image {
    color: #FFFFFF;
}
button.btn-warning:hover {
    background-image: none;
    background-color: #9F682F;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-warning:hover label, button.btn-warning:hover image {
    color: #FFFFFF;
}
button.btn-warning:active {
    background-image: none;
    background-color: #9F682F;
    border: 1px solid #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-warning:active label, button.btn-warning:active image {
    color: #FFFFFF;
}

/* 成功按钮 */
button.btn-success {
    background-image: none;
    background-color: #527B5C;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-success label {
    color: #FFFFFF;
    font-size: 12px;
    font-weight: bold;
}
button.btn-success image {
    color: #FFFFFF;
}
button.btn-success:hover {
    background-image: none;
    background-color: #44694D;
    border-color: #201C30;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-success:hover label, button.btn-success:hover image {
    color: #FFFFFF;
}
button.btn-success:active {
    background-image: none;
    background-color: #44694D;
    border: 1px solid #201C30;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-success:active label, button.btn-success:active image {
    color: #FFFFFF;
}

/* 次级线框按钮（检查更新） */
button.btn-outline-primary {
    background-image: none;
    background-color: #FAF8F5;
    border: 1px solid #465463;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-outline-primary label {
    color: #465463;
    font-size: 12px;
    font-weight: bold;
}
button.btn-outline-primary image {
    color: #465463;
}
button.btn-outline-primary:hover {
    background-image: none;
    background-color: #E3E0D6;
    border-color: #3A4755;
    box-shadow: 2px 2px 0px #201C30;
}
button.btn-outline-primary:hover label, button.btn-outline-primary:hover image {
    color: #3A4755;
}
button.btn-outline-primary:active {
    background-image: none;
    background-color: #E3E0D6;
    border: 1px solid #3A4755;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-outline-primary:active label, button.btn-outline-primary:active image {
    color: #2C3640;
}

/* 模式切换器 */
.segmented-box {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 7px;
    padding: 2px;
}
.segmented-btn {
    border-radius: 6px;
    border: none;
    background-image: none;
    box-shadow: none;
    padding: 1px 10px;
    min-width: 62px;
    min-height: 22px;
    transition: all 120ms ease;
}
.segmented-btn:focus {
    outline: none;
    box-shadow: none;
}
.segmented-btn-active, .segmented-btn-active:hover {
    background-image: none;
    background-color: #923D4D;
    box-shadow: 0 1px 2px rgba(146, 61, 77, 0.25);
}
.segmented-btn-active .seg-zh {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 10px;
}
.segmented-btn-active .seg-en {
    color: #FDE8EC;
    font-size: 8px;
}
.segmented-btn-inactive {
    background-color: transparent;
}
.segmented-btn-inactive .seg-zh {
    color: #22272D;
    font-weight: 600;
    font-size: 10px;
}
.segmented-btn-inactive .seg-en {
    color: #636A72;
    font-size: 8px;
}
.segmented-btn-inactive:hover {
    background-color: rgba(232, 228, 219, 0.85);
}

/* 顶栏开关标签与分割线 */
.topbar-switch-lbl-zh {
    font-size: 11px;
    font-weight: 600;
    color: #22272D;
}
.topbar-switch-lbl-en {
    font-size: 9px;
    color: #636A72;
}
separator.topbar-divider {
    background-color: #D8D4C8;
    min-width: 1px;
    min-height: 24px;
    margin: 0px 4px;
}

/* 按钮双行标签 */
.btn-lbl-zh,
button.btn-primary label.btn-lbl-zh,
button.btn-danger label.btn-lbl-zh,
button.btn-warning label.btn-lbl-zh,
button.btn-success label.btn-lbl-zh,
button.btn-outline label.btn-lbl-zh,
button.btn-outline-dark label.btn-lbl-zh,
button.btn-outline-primary label.btn-lbl-zh,
button.btn-repair label.btn-lbl-zh,
button.msgbox-btn label.btn-lbl-zh {
    font-weight: bold;
    font-size: 12px;
}
.btn-lbl-en,
button.btn-primary label.btn-lbl-en,
button.btn-danger label.btn-lbl-en,
button.btn-warning label.btn-lbl-en,
button.btn-success label.btn-lbl-en,
button.btn-outline label.btn-lbl-en,
button.btn-outline-dark label.btn-lbl-en,
button.btn-outline-primary label.btn-lbl-en,
button.btn-repair label.btn-lbl-en,
button.msgbox-btn label.btn-lbl-en {
    font-weight: normal;
    font-size: 9px;
    opacity: 0.90;
}

/* 卡片标题 */
.card-title-zh {
    font-weight: 600;
    font-size: 12px;
    color: #22272D;
}
.card-title-en {
    font-size: 9px;
    color: #636A72;
    font-weight: normal;
    margin-left: 8px;
}

/* 卡片容器 */
.card-frame-box {
    border: 1px solid #D8D4C8;
    border-radius: 12px;
    background-color: #FAF8F5;
    background-image: none;
    box-shadow: 0 1px 3px rgba(0,0,0,0.03);
}
.card-frame-box.card-panel-disabled {
    background-color: #E2DFD6;
    border-color: #D8D4C8;
    box-shadow: none;
}

.card-header-badge {
    font-weight: 600;
    font-size: 12px;
    color: #22272D;
    background: linear-gradient(to bottom, #ECEAE4 50%, #FAF8F5 50%);
    padding: 0 5px;
}
.card-header-badge.card-header-badge-disabled {
    color: #888E94;
    background: linear-gradient(to bottom, #ECEAE4 50%, #E2DFD6 50%);
}
.card-panel-disabled .card-title-en,
.card-panel-disabled .field-label-zh,
.card-panel-disabled .field-label-en {
    color: #888E94;
}
.card-panel-disabled entry,
entry:disabled {
    background-color: #E0DDD6;
    border-color: #CCC8BC;
    color: #8B9098;
}
.card-panel-disabled button.btn-primary:disabled,
.card-panel-disabled button.btn-danger:disabled,
button.btn-primary:disabled,
button.btn-danger:disabled {
    background-image: none;
    background-color: #D2D5DC;
    border-color: #A2A9B2;
    box-shadow: 0px 1px 0px rgba(32, 28, 48, 0.14);
}
.card-panel-disabled button.btn-primary:disabled label,
.card-panel-disabled button.btn-danger:disabled label,
button.btn-primary:disabled label,
button.btn-danger:disabled label {
    color: #8B929C;
}
.card-panel-disabled button.btn-primary:disabled image,
.card-panel-disabled button.btn-danger:disabled image,
button.btn-primary:disabled image,
button.btn-danger:disabled image {
    opacity: 0.45;
}

.card-status-label {
    background-color: transparent;
    padding: 0px 4px;
}

/* 分组外框 */
.group-frame {
    background-color: transparent;
    padding: 0px;
    margin: 2px;
}
.group-frame > border {
    border: 1px solid #D8D4C8;
    border-radius: 12px;
    background-color: #FAF8F5;
    background-image: none;
    box-shadow: 0 1px 3px rgba(0,0,0,0.03);
}
.group-frame > label {
    font-weight: normal;
    padding: 0 4px;
}
.group-frame > label,
.group-title {
    font-weight: 600;
    font-size: 12px;
    color: #22272D;
    background-color: transparent;
    padding: 0 5px;
}

/* 子分组外框 */
.sub-group-frame {
    background-color: transparent;
    padding: 6px;
}
.sub-group-frame > border {
    border: 1px solid #D8D4C8;
    border-radius: 4px;
    background-color: #FAF8F5;
    background-image: none;
}
.sub-group-frame > label {
    font-weight: normal;
    font-size: 12px;
    color: #22272D;
    background-color: transparent;
    padding: 0 4px;
}

/* 胶囊容器 */
box.pill-box button {
    min-height: 24px;
    padding: 2px 12px;
    border-radius: 4px;
    background-image: none;
    border: 1px solid #D8D4C8;
    border-bottom: 3px solid #CEC9BD;
    border-right: 3px solid #CEC9BD;
    transition: background 150ms ease;
    margin-bottom: 2px;
    margin-right: 2px;
}
box.pill-box button:checked {
    background-color: #923D4D;
    color: white;
    border: 1px solid #7D3241;
    border-bottom: 1px solid #7D3241;
    border-right: 1px solid #7D3241;
    border-top: 3px solid #682935;
    border-left: 3px solid #682935;
    margin-bottom: 0px;
    margin-right: 0px;
    margin-top: 2px;
    margin-left: 2px;
}
box.pill-box button:checked label {
    color: white;
    font-weight: bold;
    text-shadow: none;
}

/* 状态开关（TUN / Portal / 自启） */
switch.purple-switch:checked {
    background-color: #923D4D;
    border-color: #7D3241;
}
.btn-label-en {
    font-size: 10px;
    opacity: 0.55;
}
switch.purple-switch-dual {
    background-color: #923D4D;
    border-color: #7D3241;
}
switch.purple-switch-dual:checked {
    background-color: #923D4D;
    border-color: #7D3241;
}

/* 禁用与锁定状态 */
switch:disabled,
switch:disabled:checked,
switch.purple-switch:disabled,
switch.purple-switch:disabled:checked,
switch.purple-switch-dual:disabled,
switch.purple-switch-dual:disabled:checked {
    background-color: #E2DFD6;
    background-image: none;
    border-color: #D2CEC2;
    opacity: 0.6;
}
switch:disabled slider,
switch:disabled:checked slider,
switch.purple-switch:disabled slider,
switch.purple-switch:disabled:checked slider,
switch.purple-switch-dual:disabled slider,
switch.purple-switch-dual:disabled:checked slider {
    background-color: #CEC9BD;
    border-color: #B2ADA0;
    box-shadow: none;
}
.topbar-switch-lbl-zh:disabled {
    color: #B87B3B;
}
.topbar-switch-lbl-en:disabled {
    color: #9F682F;
}
.topbar-switch-item:disabled {
    opacity: 1.0;
}
button:disabled,
button.btn-secondary:disabled,
button.btn-pill:disabled {
    background-color: #E2DFD6;
    background-image: none;
    border-color: #D2CEC2;
    color: #888E94;
    box-shadow: none;
    opacity: 0.65;
}
button:disabled label,
button.btn-secondary:disabled label,
button.btn-pill:disabled label {
    color: #888E94;
}
button:disabled image {
    color: #888E94;
}
button.btn-primary:disabled,
button.btn-danger:disabled,
button.btn-warning:disabled,
button.btn-success:disabled,
button.btn-outline:disabled,
button.btn-outline-dark:disabled,
button.btn-outline-primary:disabled,
button.msgbox-btn:disabled {
    background-color: #D1D5DB;
    background-image: none;
    border-color: #A0A5AF;
    color: #9CA3AF;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px rgba(32, 28, 48, 0.24);
    opacity: 1.0;
}
button.btn-primary:disabled label,
button.btn-danger:disabled label,
button.btn-warning:disabled label,
button.btn-success:disabled label,
button.btn-outline:disabled label,
button.btn-outline-dark:disabled label,
button.btn-outline-primary:disabled label,
button.msgbox-btn:disabled label,
button.btn-primary:disabled image,
button.btn-danger:disabled image,
button.btn-warning:disabled image,
button.btn-success:disabled image,
button.btn-outline:disabled image,
button.btn-outline-dark:disabled image,
button.btn-outline-primary:disabled image,
button.msgbox-btn:disabled image {
    color: #9CA3AF;
}

/* 编辑器 */
.editor-window {
    background-color: #ECEAE4;
}
.editor-textview {
    background-color: #FFFFFF;
    color: #22272D;
}

/* 输入框 */
entry {
    border: 1px solid #D4CFBF;
    border-radius: 4px;
    padding: 2px 6px;
    min-height: 22px;
    background-color: #FFFFFF;
    background-image: none;
    color: #22272D;
    font-size: 12px;
    transition: all 150ms ease;
}
entry:focus {
    border-color: #923D4D;
    box-shadow: 0 0 0 2px rgba(146, 61, 77, 0.15);
}

/* 标签 */
.field-label {
    font-size: 12px;
    color: #22272D;
}
.field-label-zh {
    font-size: 12px;
    font-weight: normal;
    color: #22272D;
}
.field-label-en {
    font-size: 10px;
    color: #636A72;
    font-weight: normal;
}
.title-label {
    font-weight: 600;
    font-size: 12px;
}
.title-active {
    font-weight: bold;
    font-size: 12px;
    color: #465463;
}
.title-inactive {
    font-weight: bold;
    font-size: 12px;
    color: #888E94;
}

/* 编辑器文本框亮色底 */
textview, textview text {
    background-color: #FFFFFF;
    color: #22272D;
}

/* 自定义 Toggle 按钮 */
.pill-toggle {
    min-width: 40px;
    min-height: 22px;
    border-radius: 11px;
    background-color: #D2CEC2;
    background-image: none;
    border: 1px solid #CEC9BD;
    padding: 0;
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.10);
    font-size: 15px;
    color: rgba(255,255,255,0.85);
    text-shadow: 0 1px 1px rgba(0,0,0,0.15);
    outline: none;
}
.pill-toggle:checked {
    background-color: #923D4D;
    border-color: #7D3241;
    color: #ffffff;
}
.pill-toggle:hover {
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.10), 0 0 0 2px rgba(146,61,77,0.25);
}

/* 模式开关：双向都是酒红色 */
.pill-toggle-dual {
    min-width: 40px;
    min-height: 22px;
    border-radius: 11px;
    background-color: #923D4D;
    background-image: none;
    border: 1px solid #7D3241;
    padding: 0;
    font-size: 15px;
    color: #ffffff;
    text-shadow: 0 1px 1px rgba(0,0,0,0.15);
    outline: none;
    box-shadow: none;
}
.pill-toggle-dual:hover {
    box-shadow: 0 0 0 2px rgba(146,61,77,0.3);
}

/* Toast 提示 */
.toast-box {
    background-color: rgba(45, 51, 57, 0.95);
    border: 1px solid #505F70;
    border-radius: 20px;
    padding: 8px 24px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.25);
}
.toast-box label {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 12px;
}

/* 节点名称悬浮提示 */
popover.node-bubble-popover {
    background-color: #FAF8F5;
    color: #22272D;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    padding: 3px 6px;
}
popover.node-bubble-popover > * {
    background-color: transparent;
}
.node-bubble-label {
    font-size: 11px;
    font-weight: 500;
    color: #22272D;
}

/* 左侧导航栏 */
.nav-rail-box {
    background-color: #EEECE6;
    border-right: 1px solid #D8D4C8;
    padding: 10px 5px;
}
.nav-rail-btn {
    border: none;
    border-radius: 7px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 3px 1px;
    min-width: 46px;
    min-height: 54px;
}
.nav-rail-btn:hover {
    background-color: #E6E4DE;
    background-image: none;
    box-shadow: none;
}
.nav-rail-btn-active, .nav-rail-btn-active:hover {
    background-color: #923D4D;
    background-image: none;
    box-shadow: none;
}
.nav-rail-btn .nav-lbl-zh {
    font-size: 11px;
    font-weight: 600;
    color: #5A6169;
}
.nav-rail-btn .nav-lbl-en {
    font-size: 9px;
    font-weight: 600;
    color: #757C85;
}
.nav-rail-btn:hover .nav-lbl-zh {
    color: #22272D;
}
.nav-rail-btn:hover .nav-lbl-en {
    color: #646C73;
}
.nav-rail-btn-active .nav-lbl-zh, .nav-rail-btn-active:hover .nav-lbl-zh {
    color: #FFFFFF;
    font-weight: bold;
}
.nav-rail-btn-active .nav-lbl-en, .nav-rail-btn-active:hover .nav-lbl-en {
    color: #F5EBEB;
}

/* 节点页顶栏 */
.nodes-top-bar {
    padding: 8px 14px 8px 14px;
}
button.pill-tab-btn, .pill-tab-btn {
    border: 1px solid #D8D4C8;
    border-radius: 7px;
    background-color: #FAF8F5;
    background-image: none;
    box-shadow: none;
    padding: 1px 12px;
    min-height: 24px;
}
button.pill-tab-btn:hover, .pill-tab-btn:hover {
    background-color: #F0EDE6;
    border-color: #C8C4BC;
}
button.pill-tab-btn.pill-tab-btn-active, .pill-tab-btn-active,
button.pill-tab-btn.pill-tab-btn-active:hover, .pill-tab-btn-active:hover {
    background-color: #923D4D;
    background-image: none;
    border-color: #923D4D;
    box-shadow: 0 1px 2px rgba(146, 61, 77, 0.25);
}
button.pill-tab-btn .pill-zh, .pill-tab-btn .pill-zh {
    font-size: 10px;
    font-weight: 600;
    color: #22272D;
}
button.pill-tab-btn .pill-en, .pill-tab-btn .pill-en {
    font-size: 8px;
    font-weight: normal;
    color: #636A72;
}
button.pill-tab-btn.pill-tab-btn-active .pill-zh, .pill-tab-btn-active .pill-zh,
button.pill-tab-btn.pill-tab-btn-active:hover .pill-zh, .pill-tab-btn-active:hover .pill-zh {
    color: #FFFFFF;
    font-weight: bold;
}
button.pill-tab-btn.pill-tab-btn-active .pill-en, .pill-tab-btn-active .pill-en,
button.pill-tab-btn.pill-tab-btn-active:hover .pill-en, .pill-tab-btn-active:hover .pill-en {
    color: #F5EBEB;
}
.pill-tab-badge {
    background-color: rgba(0, 0, 0, 0.08);
    color: #6E747C;
    border-radius: 8px;
    padding: 0px 6px;
    min-width: 18px;
    min-height: 15px;
    font-size: 10px;
    font-weight: 600;
}
button.pill-tab-btn.pill-tab-btn-active .pill-tab-badge, .pill-tab-btn-active .pill-tab-badge {
    background-color: rgba(255, 255, 255, 0.25);
    color: #FFFFFF;
}

/* 出站模式切换 */
.outbound-mode-box {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 7px;
    padding: 2px;
}
.outbound-mode-btn {
    border: none;
    border-radius: 6px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 1px 10px;
    min-width: 49px;
    min-height: 22px;
}
.outbound-mode-btn:hover {
    background-color: rgba(232, 228, 219, 0.85);
}
.outbound-mode-btn-active, .outbound-mode-btn-active:hover {
    background-color: #923D4D;
    background-image: none;
    box-shadow: 0 1px 2px rgba(146, 61, 77, 0.25);
}
.outbound-mode-btn .mode-zh {
    font-size: 10px;
    font-weight: 600;
    color: #22272D;
}
.outbound-mode-btn .mode-en {
    font-size: 8px;
    color: #636A72;
}
.outbound-mode-btn-active .mode-zh {
    color: #FFFFFF;
    font-weight: bold;
}
.outbound-mode-btn-active .mode-en {
    color: #F5EBEB;
}

/* 代理组卡片 */
.proxy-group-card {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 9px;
    margin-bottom: 0px;
}
.proxy-group-card:hover {
    background-color: #FFFFFF;
    border-color: #C3BEB4;
}
.proxy-group-card-expanded, .proxy-group-card-expanded:hover {
    background-color: #FFFFFF;
    border-color: #A09B91;
    box-shadow: none;
}
.proxy-group-header {
    min-height: 42px;
    padding: 0px 8px;
}
button.group-header-btn, .group-header-btn {
    background: transparent;
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 2px 4px;
    border-radius: 4px;
}
button.group-header-btn:hover, .group-header-btn:hover {
    background: transparent;
    background-color: rgba(0, 0, 0, 0.03);
    border: none;
    box-shadow: none;
}
button.group-header-btn:active, .group-header-btn:active {
    background: transparent;
    background-color: rgba(0, 0, 0, 0.06);
    border: none;
    box-shadow: none;
}
button.group-header-btn:focus, .group-header-btn:focus {
    outline: none;
    box-shadow: none;
    border: none;
}
.proxy-group-title {
    font-size: 12px;
    font-weight: 600;
    color: #22272D;
}
.proxy-group-active-node {
    font-size: 10px;
    font-weight: normal;
    color: #3D434B;
}
.proxy-type-badge {
    background-color: #EBEEF4;
    color: #557489;
    font-size: 9px;
    font-weight: 600;
    border-radius: 7px;
    padding: 1px 6px;
}
.mini-action-btn {
    border: 1px solid #D8D5CC;
    border-radius: 5px;
    background-color: #F6F5F2;
    background-image: none;
    box-shadow: none;
    padding: 0;
    min-width: 22px;
    min-height: 22px;
    outline: none;
    transition: all 80ms ease;
}
.mini-action-btn:hover {
    background-color: #EEEBE4;
    border-color: #B4AFA5;
    box-shadow: none;
}
.mini-action-btn:active {
    background-color: #E2DFD8;
    box-shadow: inset 0 1px 2px rgba(0,0,0,0.1);
}

/* 代理节点卡片 */
button.proxy-node-card {
    background-color: #FAF8F5;
    background-image: none;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    box-shadow: none;
    padding: 2px 5px 2px 6px;
    min-height: 0px;
    min-width: 0px;
    outline: none;
    transition: all 80ms ease;
}
button.proxy-node-card:focus {
    outline: none;
}
button.proxy-node-card:hover {
    background-color: #FFFFFF;
    background-image: none;
    border-color: #C8C4BC;
    box-shadow: none;
}
button.proxy-node-card.proxy-node-card-active,
button.proxy-node-card.proxy-node-card-active:hover {
    background-color: #923D4D;
    background-image: none;
    border-color: #923D4D;
    box-shadow: none;
}
button.proxy-node-card .proxy-node-name {
    font-size: 11px;
    font-weight: 600;
    color: #22272D;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-name {
    color: #FFFFFF;
    font-weight: bold;
}
button.proxy-node-card .proxy-node-type-label {
    font-size: 9px;
    color: #707780;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-type-label {
    color: #F0DEE2;
}
.delay-pill {
    background-color: #F2F4F6;
    border: 1px solid transparent;
    border-radius: 999px;
    padding: 0px 5px;
    min-height: 14px;
    min-width: 20px;
    font-size: 9px;
    font-weight: 600;
}
.delay-pill:hover {
    border-color: rgba(120, 126, 134, 0.35);
}
.delay-pill label {
    font-size: 9px;
    font-weight: 600;
    color: #787E86;
}
.delay-pill.delay-good {
    background-color: #E8F7EE;
    border-color: transparent;
}
.delay-pill.delay-good:hover {
    border-color: rgba(25, 135, 84, 0.35);
}
.delay-pill.delay-good label {
    color: #198754;
}
.delay-pill.delay-medium {
    background-color: #FFF8E1;
    border-color: transparent;
}
.delay-pill.delay-medium:hover {
    border-color: rgba(180, 115, 0, 0.35);
}
.delay-pill.delay-medium label {
    color: #B47300;
}
.delay-pill.delay-bad {
    background-color: #FEEDEE;
    border-color: transparent;
}
.delay-pill.delay-bad:hover {
    border-color: rgba(220, 53, 69, 0.35);
}
.delay-pill.delay-bad label {
    color: #DC3545;
}
.delay-pill.delay-testing {
    background-color: #EBEEF4;
    border-color: transparent;
}
.delay-pill.delay-testing:hover {
    border-color: rgba(85, 116, 137, 0.35);
}
.delay-pill.delay-testing label {
    color: #557489;
}
button.proxy-node-card.proxy-node-card-active .delay-pill {
    background-color: #FFFFFF;
    border-color: transparent;
}
button.proxy-node-card.proxy-node-card-active .delay-pill:hover {
    background-color: #FFFFFF;
    border-color: rgba(255, 255, 255, 0.55);
}
button.proxy-node-card.proxy-node-card-active .delay-pill label {
    color: #923D4D;
    font-weight: bold;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-good label {
    color: #198754;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-medium label {
    color: #B47300;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-bad label {
    color: #DC3545;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-testing label {
    color: #557489;
}

/* Provider 卡片 */
.proxy-provider-card {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 10px;
    padding: 6px 10px;
    margin-bottom: 0px;
}
.proxy-provider-card:hover {
    background-color: #FFFFFF;
    border-color: #C3BEB4;
}
.proxy-provider-card-expanded, .proxy-provider-card-expanded:hover {
    background-color: #FFFFFF;
    border-color: #A09B91;
    box-shadow: none;
}
.provider-traffic-label {
    font-size: 11px;
    color: #557489;
}
.provider-expire-label {
    font-size: 11px;
    color: #AA6E32;
}
.provider-traffic-bar {
    border-radius: 2px;
    min-height: 5px;
}
.provider-traffic-bar trough {
    background-color: #E8E5DC;
    border-radius: 2px;
}
.provider-traffic-bar progress {
    background-color: #557489;
    border-radius: 2px;
}
.provider-traffic-bar.provider-traffic-bar-high progress {
    background-color: #B43C3C;
}
.metrics-vdivider {
    background-color: #DDD9CE;
    min-width: 1px;
}

/* 运行指标 */
.metric-label {
    font-size: 10px;
    color: #7A828A;
}
.metric-value {
    font-size: 10px;
    font-weight: 600;
    color: #22272D;
}
.proxy-group-grid-wrap {
    background-color: #FFFFFF;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}
.nodes-empty-box {
    background-color: transparent;
}
.nodes-empty-title {
    font-size: 13px;
    font-weight: bold;
    color: #923D4D;
}
.nodes-empty-sub {
    font-size: 11px;
    color: #6E747C;
}
dialog.msgbox-dialog, .msgbox-dialog {
    background-color: #ECEAE4;
}
.msgbox-body-title {
    font-size: 13px;
    font-weight: 600;
    color: #22272D;
}
.msgbox-body-desc {
    font-size: 12px;
    color: #7A828A;
}
.update-header-box {
    border-bottom: 1px solid #D8D4C8;
    padding: 14px 20px 12px 20px;
}
.update-notes-label {
    font-size: 12.5px;
    font-weight: 600;
    color: #22272D;
}
.update-changelog-card {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
}
.update-changelog-scroll {
    background-color: transparent;
    border: none;
}
.update-changelog-view,
.update-changelog-view text {
    background-color: transparent;
    color: #2D3138;
    font-size: 12.5px;
}
.msgbox-footer {
    background-color: transparent;
    border-top: 1px solid #D8D4C8;
    border-radius: 0px 0px 8px 8px;
    padding: 8px 16px;
}
button.msgbox-btn {
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    background-image: none;
    border: 1px solid #201C30;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.msgbox-btn:active {
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.msgbox-btn label {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 12px;
}
button.msgbox-btn label.btn-lbl-en {
    opacity: 0.85;
}
button.msgbox-btn image,
button.msgbox-btn:hover image,
button.msgbox-btn:active image,
button.msgbox-btn:hover label,
button.msgbox-btn:active label {
    color: #FFFFFF;
}
button.msgbox-btn-stop {
    background-color: #923D4D;
    border: 1px solid #201C30;
}
button.msgbox-btn-stop:hover, button.msgbox-btn-stop:active {
    background-color: #7D3241;
    border-color: #201C30;
}
button.msgbox-btn-keep {
    background-color: #527B5C;
    border: 1px solid #201C30;
}
button.msgbox-btn-keep:hover, button.msgbox-btn-keep:active {
    background-color: #44694D;
    border-color: #201C30;
}
button.msgbox-btn-cancel {
    background-color: #B87B3B;
    border: 1px solid #201C30;
}
button.msgbox-btn-cancel:hover, button.msgbox-btn-cancel:active {
    background-color: #9F682F;
    border-color: #201C30;
}
progressbar.update-progress-bar trough {
    background-color: #E2DFD6;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    min-height: 10px;
}
progressbar.update-progress-bar progress {
    background-color: #527B5C;
    border-radius: 6px;
    min-height: 10px;
}
.card-status-zh {
    font-size: 13px;
    font-weight: 600;
}
.card-status-en {
    font-size: 10px;
}

/* 自定义节点、高级设置与 YAML 编辑器 */
.btn-custom-nodes {
    background-image: none;
    background-color: #527B5C;
    border: 1px solid #201C30;
    border-radius: 7px;
    padding: 0px 7px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
.btn-custom-nodes:hover {
    background-color: #44694D;
}
.btn-custom-nodes:active {
    background-color: #44694D;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
.btn-custom-nodes label {
    color: #FFFFFF;
}
.btn-custom-nodes .custom-btn-zh {
    font-size: 11px;
    font-weight: bold;
    color: #FFFFFF;
}
.btn-custom-nodes .custom-btn-en {
    font-size: 10px;
    color: rgba(255, 255, 255, 0.84);
}
.btn-custom-nodes label.custom-count-badge,
.custom-count-badge {
    background-color: #FFFFFF;
    border: none;
    border-radius: 99px;
    padding: 0px 5px;
    min-width: 18px;
    min-height: 16px;
    font-size: 10.5px;
    font-weight: bold;
    color: #2E5238;
}
.btn-custom-nodes:disabled {
    background-color: #D1D5DB;
    border-color: #A0A5AF;
    box-shadow: 2px 2px 0px rgba(32, 28, 48, 0.24);
    opacity: 0.9;
}
.btn-custom-nodes:disabled label,
.btn-custom-nodes:disabled .custom-btn-zh,
.btn-custom-nodes:disabled .custom-btn-en {
    color: #8A919B;
    background-color: transparent;
}
.btn-custom-nodes:disabled label.custom-count-badge,
.btn-custom-nodes:disabled .custom-count-badge {
    color: #8A919B;
    background-color: rgba(255, 255, 255, 0.55);
    border-color: #C2C6CC;
}
.adv-field-label {
    font-size: 11.5px;
    font-weight: normal;
    color: #22272D;
}

button.btn-repair {
    background-image: none;
    background-color: #B87B3B;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 2px 12px;
    min-height: 26px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.btn-repair:hover {
    background-color: #A56C2F;
}
button.btn-repair:active {
    background-color: #935D25;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.btn-repair label,
button.btn-repair image {
    color: #FFFFFF;
}

.adv-section-divider {
    background-color: #E2DFD8;
    min-height: 1px;
    margin: 2px 0px;
}

button.eye-btn-closed {
    background-image: none;
    background-color: #527B5C;
    border: 1px solid #201C30;
    border-radius: 6px;
    min-width: 30px;
    min-height: 24px;
    padding: 0px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.eye-btn-closed:hover {
    background-color: #44694D;
}
button.eye-btn-closed:active {
    background-color: #44694D;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}
button.eye-btn-open {
    background-image: none;
    background-color: #923D4D;
    border: 1px solid #201C30;
    border-radius: 6px;
    min-width: 30px;
    min-height: 24px;
    padding: 0px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 80ms ease;
}
button.eye-btn-open:hover {
    background-color: #7D3241;
}
button.eye-btn-open:active {
    background-color: #7D3241;
    margin: 2px 0px 0px 2px;
    box-shadow: none;
}

.override-block-chip {
    background-color: #465463;
    border: 1px solid #201C30;
    border-radius: 8px;
    padding: 3px 10px 3px 12px;
    min-height: 36px;
    margin: 0px 2px 2px 0px;
    box-shadow: 2px 2px 0px #201C30;
    transition: all 100ms ease;
}
.override-block-chip:hover {
    background-color: #3A4755;
}
.override-block-chip-disabled {
    background-color: #D1D5DB;
    border-color: #A0A5AF;
    box-shadow: 2px 2px 0px rgba(32, 28, 48, 0.24);
    opacity: 1.0;
}
.override-chip-open-btn {
    background: transparent;
    border: none;
    padding: 0px;
    box-shadow: none;
}
.override-chip-open-btn:hover {
    background: transparent;
}
.override-chip-lbl {
    font-size: 12.5px;
    font-weight: bold;
    color: #FFFFFF;
}
.override-block-chip-disabled .override-chip-lbl {
    color: #8A919B;
}
.override-block-chip-disabled switch.override-block-switch,
.override-block-chip-disabled switch.override-block-switch:checked {
    background-color: #B6BCC4;
    border-color: rgba(160, 165, 175, 0.45);
}
.override-block-chip-disabled switch.override-block-switch slider {
    background-color: #ECEEF0;
}
.override-block-chip switch.override-block-switch {
    background-color: #6C7886;
    border: 1px solid rgba(255, 255, 255, 0.22);
    min-width: 36px;
    min-height: 20px;
}
.override-block-chip switch.override-block-switch:hover {
    background-color: #7A8796;
}
.override-block-chip switch.override-block-switch:checked {
    background-color: #5EA36E;
    border-color: rgba(255, 255, 255, 0.25);
}

.override-block-card {
    background-color: #FFFFFF;
    border: 1px solid #D8D4C8;
    border-radius: 10px;
    padding: 9px 11px;
    transition: all 120ms ease;
}
.override-block-card:hover {
    border-color: #923D4D;
    background-color: #FCFBF9;
}
.override-block-card-paused {
    background-color: #F4F1EA;
    border-color: #DFDBD0;
}
.override-block-card-disabled {
    background-color: #F1EFEA;
    opacity: 0.65;
}
.override-card-btn {
    background: transparent;
    border: none;
    padding: 0px;
    box-shadow: none;
}
.override-card-btn:hover {
    background: transparent;
}
.override-card-title-zh {
    font-size: 13px;
    font-weight: bold;
    color: #22272D;
}
.override-card-title-en {
    font-size: 10px;
    color: #636A72;
}
.override-card-sub {
    font-size: 10px;
    color: #7D776E;
}
.override-status-pill {
    border-radius: 99px;
    padding: 1px 7px;
    font-size: 10px;
    font-weight: bold;
}
.override-status-on {
    background-color: #E7F3EA;
    color: #2E6A42;
    border: 1px solid #B8D7C0;
}
.override-status-off {
    background-color: #EFECE5;
    color: #767B82;
    border: 1px solid #D8D4C8;
}
.override-status-paused {
    background-color: #F9ECEF;
    color: #923D4D;
    border: 1px solid #E2C0C8;
}

switch.green-switch:checked {
    background-color: #527B5C;
    border-color: #3F6146;
}
switch.green-switch:disabled,
switch.green-switch:disabled:checked {
    background-color: #E2DFD6;
    border-color: #D2CEC2;
    opacity: 0.6;
}

.morandi-dialog,
dialog.morandi-dialog {
    background-color: #ECEAE4;
}
.custom-dlg-header {
    background-color: #ECEAE4;
    border-bottom: 1px solid #D8D4C8;
    padding: 8px 16px;
}
.custom-dlg-footer {
    background-color: transparent;
    border-top: 1px solid #D8D4C8;
    border-radius: 0px 0px 8px 8px;
    padding: 8px 16px;
}
.custom-card-divider {
    background-color: #EFECE4;
    min-height: 1px;
    margin: 1px 0px;
}
button.btn-import-add {
    min-height: 31px;
    padding: 2px 12px;
    border-radius: 8px;
}
button.btn-import-add label {
    font-size: 11.5px;
    font-weight: bold;
    color: #FFFFFF;
}
switch.card-mini-switch {
    min-width: 30px;
    min-height: 16px;
    border-radius: 10px;
}
switch.card-mini-switch slider {
    min-width: 12px;
    min-height: 12px;
    border-radius: 8px;
    margin: 1px;
}
.editor-header-title {
    font-size: 14px;
    font-weight: bold;
    color: #22272D;
}
.editor-header-hint {
    font-size: 11px;
    color: #636A72;
}
.code-editor-shell {
    background-color: #FFFFFF;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
}
.code-editor-view,
.code-editor-view text {
    background-color: #FFFFFF;
    color: #2D3339;
    font-family: "JetBrains Mono", "Cascadia Mono", "Fira Code", "Noto Sans Mono", "DejaVu Sans Mono", monospace;
    font-size: 13px;
}
.code-editor-placeholder {
    color: #999DA4;
    font-family: "Noto Sans", "Noto Sans CJK SC", sans-serif;
    font-size: 10.5px;
    padding: 6px 8px;
}
.editor-status-bar {
    padding: 2px 2px 0px 2px;
}
.editor-status-msg {
    font-size: 11px;
    font-weight: 600;
}
.editor-status-ok {
    color: #2E6A42;
}
.editor-status-error {
    color: #923D4D;
}
.editor-status-pos {
    font-size: 11px;
    font-family: monospace;
    color: #636A72;
}

popover.flag-picker-popover {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
    box-shadow: 0 6px 16px rgba(0, 0, 0, 0.14);
}
.flag-picker-title {
    font-size: 12px;
    font-weight: bold;
    color: #22272D;
}
.flag-picker-footer {
    font-size: 11px;
    color: #636A72;
}
button.flag-picker-cell {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px;
    min-width: 34px;
    min-height: 34px;
}
button.flag-picker-cell:hover,
button.flag-picker-cell:focus {
    background-color: #EAE5DA;
    border-color: #D8D4C8;
}

.custom-import-card {
    background-color: #FFFFFF;
    border: 1px solid #D8D4C8;
    border-radius: 10px;
    padding: 10px;
}
.role-seg-box {
    background-color: #EFECE4;
    border: 1px solid #D5D0C3;
    border-radius: 6px;
    padding: 2px;
}
button.role-seg-btn {
    background-color: transparent;
    background-image: none;
    border: none;
    border-radius: 4.5px;
    padding: 1px 8px;
    min-height: 20px;
    font-size: 10.5px;
    font-weight: bold;
    color: #5D636A;
}
button.role-seg-btn:hover {
    background-color: #EAE5DA;
}
button.role-seg-btn.role-seg-active {
    background-image: linear-gradient(to bottom, #8B3647, #9B4052);
    background-color: #923D4D;
    color: #FFFFFF;
}
button.role-seg-btn.role-seg-active label {
    color: #FFFFFF;
}
.custom-stats-lbl {
    font-size: 12px;
    font-weight: bold;
    color: #923D4D;
}
button.custom-card-action-btn {
    min-height: 20px;
    padding: 1px 6px;
    border-radius: 5px;
    box-shadow: 1.5px 1.5px 0px #201C30;
}
button.custom-card-action-btn label {
    font-size: 11px;
    font-weight: bold;
}
.custom-empty-zh {
    font-size: 14px;
    font-weight: bold;
    color: #5D636A;
}
.custom-empty-en {
    font-size: 11px;
    color: #888D94;
}
.custom-cards-scroll {
    background-color: transparent;
}
frame.custom-node-card {
    background-color: #FFFFFF;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
}
frame.custom-node-card-disabled {
    background-color: #F4F2EC;
    opacity: 1.0;
}
frame.custom-node-card-disabled .custom-node-name {
    color: #8B929A;
}
frame.custom-node-card-disabled .custom-node-sub {
    color: #A6ACB3;
}
frame.custom-node-card-disabled .custom-card-divider {
    background-color: #E5E2D9;
}
.custom-node-name {
    font-size: 12px;
    font-weight: bold;
    color: #22272D;
}
.custom-node-sub {
    font-size: 10px;
    color: #6E747C;
}
button.role-pill-btn {
    border-radius: 5px;
    padding: 1px 6px;
    min-height: 18px;
    border: 1px solid #D5D0C3;
}
.role-pill-lbl {
    font-size: 10px;
    font-weight: bold;
}
button.role-pill-direct {
    background-color: #EFECE4;
    border-color: #D5D0C3;
}
button.role-pill-direct:hover {
    background-color: #E3DFD4;
}
button.role-pill-direct .role-pill-lbl {
    color: #5C636B;
}
button.role-pill-entry {
    background-color: #E2EEF5;
    border-color: #ADC9DC;
}
button.role-pill-entry:hover {
    background-color: #D2E5F0;
}
button.role-pill-entry .role-pill-lbl {
    color: #2B5B84;
}
button.role-pill-exit {
    background-color: #F4E4E7;
    border-color: #D8B2BA;
}
button.role-pill-exit:hover {
    background-color: #EBD4D9;
}
button.role-pill-exit .role-pill-lbl {
    color: #923D4D;
}
button.role-pill-btn:disabled {
    background-color: #ECEAE3;
    border-color: #DDD9CE;
}
button.role-pill-btn:disabled .role-pill-lbl {
    color: #A6ACB3;
}
button.udp-pill-btn {
    border-radius: 5px;
    padding: 1px 6px;
    min-height: 18px;
    font-size: 10px;
    font-weight: bold;
}
button.udp-pill-on {
    background-color: #E3F1E7;
    border: 1px solid #B7D8C1;
    color: #2F6F44;
}
button.udp-pill-on:hover {
    background-color: #D4E9DA;
}
button.udp-pill-on label {
    color: #2F6F44;
}
button.udp-pill-off {
    background-color: #E5E2D9;
    border: 1px solid #D1CCC0;
    color: #6B727A;
}
button.udp-pill-off:hover {
    background-color: #DDD9CE;
}
button.udp-pill-off label {
    color: #6B727A;
}
button.udp-pill-btn:disabled {
    background-color: #ECEAE3;
    border-color: #DDD9CE;
    color: #A6ACB3;
}
button.udp-pill-btn:disabled label {
    color: #A6ACB3;
}
button.node-card-edit-btn {
    background-color: #F4F1EA;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    padding: 2px 7px;
    min-height: 20px;
    font-size: 10px;
    font-weight: 600;
    color: #465463;
}
button.node-card-edit-btn:hover {
    background-color: #EAE5DA;
}
button.node-card-del-btn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px 7px;
    min-height: 20px;
    font-size: 11px;
    font-weight: bold;
    color: #923D4D;
}
button.node-card-del-btn:hover {
    background-color: #F9ECEF;
    border-color: #E2C0C8;
}
"""


CSS_GAME_MODE = """
/* 游戏模式暗色基底 */
*:focus { outline-width: 0px; outline-style: none; outline-color: transparent; outline: none; }
window, dialog, .dialog-vbox {
    background-color: #171A1E;
    background-image: none;
}
* {
    font-family: "Noto Sans CJK SC", "Microsoft YaHei UI", sans-serif;
    font-size: 14px;
    color: #C6D0DB;
    text-shadow: none;
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}
button, button:hover, button:active, button:focus, button:checked, button:backdrop, button:disabled,
image, button image, button:hover image, button:active image, button:focus image, button:checked image, button:backdrop image, button:disabled image {
    -gtk-icon-shadow: none;
    -gtk-icon-effect: none;
}

/* 侧栏 */
.gm-sidebar {
    background-color: #13161A;
    padding: 16px 0;
}
.gm-sidebar-btn {
    background-image: none;
    background-color: transparent;
    border: none;
    border-radius: 0;
    padding: 12px 20px;
    min-height: 36px;
    box-shadow: none;
    border-left: 3px solid transparent;
    transition: all 150ms ease;
}
.gm-sidebar-btn label {
    color: #76808C;
    font-size: 14px;
    font-weight: normal;
    text-shadow: none;
}
.gm-sidebar-btn:hover {
    background-color: #1F242B;
}
.gm-sidebar-btn:hover label {
    color: #C6D0DB;
}
.gm-sidebar-btn.active {
    background-color: #1F242B;
    border-left: 3px solid #8B3647;
}
.gm-sidebar-btn.active label {
    color: #FFFFFF;
    font-weight: bold;
}
/* 手柄导航焦点框 */
.gm-sidebar-btn:focus {
    box-shadow: inset 0 0 0 2px rgba(139, 54, 71, 0.6);
    outline: none;
}

/* 顶栏 */
.gm-topbar {
    background-color: #13161A;
    padding: 12px 24px;
}
.gm-topbar label.gm-title {
    color: #FFFFFF;
    font-size: 20px;
    font-weight: bold;
}
.gm-topbar label.gm-hint {
    color: #76808C;
    font-size: 13px;
}

/* 内容区 */
.gm-content {
    background-color: #171A1E;
    padding: 20px 32px;
}

/* 暗色卡片容器 */
.gm-card {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 12px;
    padding: 16px 20px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.28);
}
.gm-card label.gm-card-title {
    color: #FFFFFF;
    font-size: 15px;
    font-weight: bold;
}
.gm-card label.gm-card-desc {
    color: #76808C;
    font-size: 12px;
}

/* 暗色常规按钮 */
button.gm-btn {
    background-image: linear-gradient(to bottom, #363F4B 0%, #2B333E 100%);
    background-color: #2B333E;
    border: 1px solid #232A33;
    border-bottom: 2px solid #1A2027;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.12), 0 2px 4px rgba(0,0,0,0.25);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn:hover {
    background-image: linear-gradient(to bottom, #404B59 0%, #343E4B 100%);
    background-color: #343E4B;
}
button.gm-btn:active {
    background-image: linear-gradient(to bottom, #232A33 0%, #1D232B 100%);
    background-color: #1D232B;
    border: 1px solid #1D232B;
    border-top: 2px solid #14181E;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn:focus {
    box-shadow: 0 0 0 2px #5E7A99, 0 0 8px rgba(94, 122, 153, 0.4);
    outline: none;
}
button.gm-btn-update {
    border-radius: 12px;
}

/* 暗色主按钮 */
button.gm-btn-primary {
    background-image: linear-gradient(to bottom, #4A5D70 0%, #3B4B5B 100%);
    background-color: #3B4B5B;
    border: 1px solid #2F3D4A;
    border-bottom: 2px solid #232D37;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-primary label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-primary:hover {
    background-image: linear-gradient(to bottom, #576D83 0%, #445668 100%);
    background-color: #445668;
}
button.gm-btn-primary:active {
    background-image: linear-gradient(to bottom, #2F3D4A 0%, #25303B 100%);
    background-color: #25303B;
    border: 1px solid #25303B;
    border-top: 2px solid #1A232B;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-primary:focus {
    box-shadow: 0 0 0 2px #7A9AB8, 0 0 8px rgba(122, 154, 184, 0.5);
    outline: none;
}

/* 暗色停止按钮 */
button.gm-btn-danger {
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    background-color: #762D3C;
    border: 1px solid #5F212D;
    border-bottom: 2px solid #481721;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-danger label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-danger:hover {
    background-image: linear-gradient(to bottom, #9E4053 0%, #863444 100%);
    background-color: #863444;
}
button.gm-btn-danger:active {
    background-image: linear-gradient(to bottom, #5F212D 0%, #4E1924 100%);
    background-color: #4E1924;
    border: 1px solid #4E1924;
    border-top: 2px solid #381018;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-danger:focus {
    box-shadow: 0 0 0 2px #B85065, 0 0 8px rgba(184, 80, 101, 0.5);
    outline: none;
}

/* 暗色启动按钮 */
button.gm-btn-success {
    background-image: linear-gradient(to bottom, #547F5E 0%, #446A4D 100%);
    background-color: #446A4D;
    border: 1px solid #36553E;
    border-bottom: 2px solid #273E2D;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-success label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-success:hover {
    background-image: linear-gradient(to bottom, #60906C 0%, #4E7958 100%);
    background-color: #4E7958;
}
button.gm-btn-success:active {
    background-image: linear-gradient(to bottom, #36553E 0%, #2B4431 100%);
    background-color: #2B4431;
    border: 1px solid #2B4431;
    border-top: 2px solid #1E3223;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-success:focus {
    box-shadow: 0 0 0 2px #6AA078, 0 0 8px rgba(106, 160, 120, 0.5);
    outline: none;
}

/* 暗色重启按钮 */
button.gm-btn-warning {
    background-image: linear-gradient(to bottom, #BC7F3F 0%, #A26A30 100%);
    background-color: #A26A30;
    border: 1px solid #845524;
    border-bottom: 2px solid #66401A;
    border-radius: 8px;
    padding: 8px 16px;
    min-height: 36px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18), 0 2px 4px rgba(0,0,0,0.3);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-warning label {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn-warning:hover {
    background-image: linear-gradient(to bottom, #CA8C4B 0%, #B07436 100%);
    background-color: #B07436;
}
button.gm-btn-warning:active {
    background-image: linear-gradient(to bottom, #845524 0%, #6D451C 100%);
    background-color: #6D451C;
    border: 1px solid #6D451C;
    border-top: 2px solid #523313;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
    padding: 8px 16px;
}
button.gm-btn-warning:focus {
    box-shadow: 0 0 0 2px #D69856, 0 0 8px rgba(214, 152, 86, 0.5);
    outline: none;
}

/* 暗色退出按钮 */
button.gm-btn-exit {
    background-image: linear-gradient(to bottom, #4A5D70 0%, #3B4B5B 100%);
    background-color: #3B4B5B;
    border: 1px solid #2F3D4A;
    border-bottom: 3px solid #232D37;
    border-radius: 10px;
    padding: 12px 24px;
    min-height: 48px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.2), 0 2px 6px rgba(0,0,0,0.35);
    transition: background 150ms ease, box-shadow 150ms ease;
}
button.gm-btn-exit label {
    color: #FFFFFF;
    font-size: 16px;
    font-weight: bold;
}
button.gm-btn-exit:hover {
    background-image: linear-gradient(to bottom, #576D83 0%, #445668 100%);
    background-color: #445668;
}
button.gm-btn-exit:active {
    background-image: linear-gradient(to bottom, #2F3D4A 0%, #25303B 100%);
    background-color: #25303B;
    border: 1px solid #25303B;
    border-top: 3px solid #1A232B;
    box-shadow: inset 0 2px 4px rgba(0,0,0,0.4);
}
button.gm-btn-exit:focus {
    box-shadow: 0 0 0 2px #7A9AB8, 0 0 8px rgba(122, 154, 184, 0.5);
    outline: none;
}

/* 游戏模式模式切换器 */
.gm-segmented-box {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 18px;
    padding: 3px;
}
.gm-segmented-btn {
    border-radius: 15px;
    border: none;
    background-image: none;
    box-shadow: none;
    padding: 4px 16px;
    min-height: 32px;
}
.gm-segmented-btn:focus {
    outline: none;
    box-shadow: 0 0 0 2px #5E7A99;
}
.gm-segmented-btn.segmented-btn-active {
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    background-color: #8B3647;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
.gm-segmented-btn.segmented-btn-active .seg-zh {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 13px;
}
.gm-segmented-btn.segmented-btn-active .seg-en {
    color: #FCE7EC;
    font-size: 10px;
}
.gm-segmented-btn.segmented-btn-inactive {
    background-color: transparent;
}
.gm-segmented-btn.segmented-btn-inactive .seg-zh {
    color: #8B949E;
    font-weight: bold;
    font-size: 13px;
}
.gm-segmented-btn.segmented-btn-inactive .seg-en {
    color: #555E68;
    font-size: 10px;
}
.gm-segmented-btn.segmented-btn-inactive:hover {
    background-color: rgba(255, 255, 255, 0.06);
}

/* 游戏模式双行按钮标签 */
button.gm-btn .gm-btn-lbl-zh,
button.gm-btn-primary .gm-btn-lbl-zh,
button.gm-btn-danger .gm-btn-lbl-zh {
    color: #FFFFFF;
    font-size: 13px;
    font-weight: bold;
}
button.gm-btn .gm-btn-lbl-en,
button.gm-btn-primary .gm-btn-lbl-en,
button.gm-btn-danger .gm-btn-lbl-en {
    color: rgba(255, 255, 255, 0.75);
    font-size: 10px;
    font-weight: normal;
}
button.gm-btn-exit .gm-btn-lbl-zh {
    color: #FFFFFF;
    font-size: 16px;
    font-weight: bold;
}
button.gm-btn-exit .gm-btn-lbl-en {
    color: rgba(255, 255, 255, 0.8);
    font-size: 11px;
    font-weight: normal;
}

/* 游戏模式状态指示 */
.gm-status-dot {
    font-size: 15px;
}
.gm-status-zh {
    font-size: 13px;
    font-weight: bold;
}
.gm-status-en {
    font-size: 10px;
}

/* 暗色开关 */
switch, switch:focus, switch slider, switch:focus slider {
    outline: none;
    outline-width: 0px;
    outline-style: none;
    outline-color: transparent;
    -gtk-outline-radius: 0px;
}
switch, switch *, switch label, switch image {
    font-size: 0px;
    color: transparent;
    -gtk-icon-source: none;
    text-shadow: none;
}
switch, switch.gm-tun-switch {
    background-color: #262D36;
    border: 1px solid #36404E;
    border-radius: 13px;
    min-width: 44px;
    min-height: 22px;
    font-size: 0;
    color: transparent;
    -gtk-icon-source: none;
    transition: all 150ms ease;
}
switch:checked, switch.gm-tun-switch:checked {
    background-color: #8B3647;
    border-color: #722B39;
}
switch slider, switch:checked slider, switch.gm-tun-switch slider, switch.gm-tun-switch:checked slider {
    background-color: #FFFFFF;
    background-image: none;
    border-radius: 11px;
    min-width: 18px;
    min-height: 18px;
    margin: 1px;
    border: 1px solid #B0BAC6;
    box-shadow: 0 1px 3px rgba(0,0,0,0.3);
    outline: none;
    -gtk-outline-radius: 0px;
}
switch:focus, switch.gm-tun-switch:focus {
    box-shadow: 0 0 0 2px #5E7A99, 0 0 8px rgba(94, 122, 153, 0.4);
    outline: none;
}
switch:disabled,
switch:disabled:checked,
switch.gm-tun-switch:disabled,
switch.gm-tun-switch:disabled:checked {
    background-color: #20262E;
    background-image: none;
    border-color: #2D3540;
    opacity: 0.45;
}
switch:disabled slider,
switch:disabled:checked slider,
switch.gm-tun-switch:disabled slider,
switch.gm-tun-switch:disabled:checked slider {
    background-color: #555E6B;
    border-color: #3B4450;
    box-shadow: none;
}
.gm-card:disabled {
    background-color: #1A1E24;
    border-color: #252B34;
    box-shadow: none;
}
.gm-row-title:disabled {
    color: #5C6573;
}
label.gm-auth-hint,
label.gm-auth-hint:disabled {
    color: #D49A42;
    font-size: 11px;
}
button.gm-btn:disabled,
button.gm-btn-primary:disabled,
button.gm-btn-success:disabled,
button.gm-btn-warning:disabled,
button.gm-btn-danger:disabled {
    background-color: #1F242B;
    background-image: none;
    border-color: #2B333E;
    color: #555E6B;
    opacity: 0.5;
    box-shadow: none;
}
button.gm-btn:disabled label,
button.gm-btn-primary:disabled label,
button.gm-btn-success:disabled label,
button.gm-btn-warning:disabled label,
button.gm-btn-danger:disabled label {
    color: #555E6B;
}

/* 输入框 */
entry {
    background-color: #262D36;
    background-image: none;
    color: #C6D0DB;
    border: 1px solid #36404E;
    border-radius: 6px;
    padding: 6px 10px;
    min-height: 28px;
    font-size: 13px;
}
entry:focus {
    border-color: #5E7A99;
    box-shadow: 0 0 0 2px rgba(94, 122, 153, 0.4);
}
entry placeholder {
    color: #76808C;
}

/* 分割线 */
separator {
    background-color: #2B333E;
    min-height: 1px;
}

/* 底部提示栏 */
.gm-bottombar {
    background-color: #13161A;
    padding: 8px 24px;
}
.gm-bottombar label {
    color: #76808C;
    font-size: 12px;
}
.gm-bottombar label.gm-key-hint {
    color: #C6D0DB;
    font-weight: bold;
    font-size: 12px;
}

/* 暗色 Toast */
.toast-box {
    background-color: rgba(59, 75, 91, 0.95);
    border: 1px solid #4A5D70;
    border-radius: 20px;
    padding: 8px 24px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.4);
}
.toast-box label {
    color: white;
    font-weight: bold;
    font-size: 13px;
}

/* 节点名称悬浮提示 */
popover.node-bubble-popover {
    background-color: #FAF8F5;
    color: #2D3339;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    padding: 3px 6px;
}
popover.node-bubble-popover > * {
    background-color: transparent;
}
.node-bubble-label {
    font-size: 11px;
    font-weight: 500;
    color: #2D3339;
}

/* 状态指示 */
.gm-status-dot-running {
    color: #3CB371;
}
.gm-status-dot-stopped {
    color: #DC3545;
}

/* 设置行 */
.gm-row {
    padding: 8px 0;
}
.gm-row label.gm-row-label {
    color: #C6D0DB;
    font-size: 14px;
}
.gm-row label.gm-row-desc {
    color: #76808C;
    font-size: 12px;
}

/* 暗色弹窗与气泡 */
popover, popover > *, messagedialog, messagedialog > * {
    background-color: #23282E;
    color: #C6D0DB;
}

/* 暗色 Tooltip */
tooltip,
tooltip.background,
tooltip.csd,
tooltip window,
window.background.tooltip,
.tooltip {
    background-color: #23282E;
    background-image: none;
    color: #C6D0DB;
    border: 1px solid #3A424D;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.35);
    padding: 6px 10px;
}
tooltip.csd > decoration {
    background-color: #23282E;
    border: 1px solid #3A424D;
    border-radius: 6px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.35);
}
tooltip * {
    background-color: transparent;
    color: #C6D0DB;
}
tooltip label {
    background-color: transparent;
    color: #C6D0DB;
    font-size: 12px;
    padding: 2px 4px;
}

/* 编辑器弹窗 (游戏模式) */
.editor-window {
    background-color: #1A1F24;
}
.editor-textview, textview, textview text {
    background-color: #23282E;
    color: #C6D0DB;
}

button label {
    margin-bottom: 0;
}

/* 游戏模式顶栏 */
.gm-topbar {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 14px;
    padding: 8px 18px;
    min-height: 54px;
}
.gm-topbar-title {
    color: #FFFFFF;
    font-size: 16px;
    font-weight: bold;
    letter-spacing: 0.4px;
}
.gm-topbar-badge {
    background-color: #1A1F26;
    border: 1px solid #28323F;
    border-radius: 6px;
    padding: 2px 8px;
}
.gm-topbar-badge label {
    font-size: 11px;
    font-weight: bold;
}
.gm-topbar-tabs {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 18px;
    padding: 3px;
}
.gm-topbar-tab-btn {
    background-image: none;
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 15px;
    box-shadow: none;
    padding: 4px 20px;
    min-height: 36px;
    min-width: 112px;
    transition: all 120ms ease;
}
.gm-topbar-tab-btn:hover {
    background-color: rgba(255, 255, 255, 0.06);
}
.gm-topbar-tab-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.55);
}
.gm-topbar-tab-btn.active {
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    background-color: #8B3647;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
.gm-topbar-tab-btn .tab-zh {
    font-size: 13px;
    font-weight: bold;
    color: #8B949E;
}
.gm-topbar-tab-btn .tab-en {
    font-size: 9.5px;
    color: #555E68;
}
.gm-topbar-tab-btn.active .tab-zh {
    color: #FFFFFF;
}
.gm-topbar-tab-btn.active .tab-en {
    color: #FCE7EC;
}
.gm-key-badge {
    background-color: #262D36;
    border: 1px solid #36414E;
    border-radius: 4px;
    padding: 1px 5px;
    font-size: 9.5px;
    font-weight: bold;
    color: #9AA4B2;
}
.gm-topbar-tab-btn.active .gm-key-badge {
    background-color: rgba(255, 255, 255, 0.2);
    border-color: rgba(255, 255, 255, 0.3);
    color: #FFFFFF;
}
button.gm-btn-top-exit {
    padding: 6px 14px;
    min-height: 36px;
    border-radius: 10px;
}
button.gm-btn-top-exit:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.55);
}
button.gm-btn-top-exit .gm-key-badge {
    background-color: rgba(255, 255, 255, 0.16);
    border-color: rgba(255, 255, 255, 0.28);
    color: #FFFFFF;
}

/* 游戏模式导航栏 */
.nav-rail-box {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 12px;
    padding: 8px 4px;
}
.nav-rail-btn {
    border: none;
    border-radius: 8px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 6px 4px;
    min-width: 52px;
    min-height: 60px;
}
.nav-rail-btn:hover {
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    box-shadow: none;
}
.nav-rail-btn:focus {
    box-shadow: 0 0 0 2px #5E7A99, 0 0 8px rgba(94, 122, 153, 0.4);
    outline: none;
}
.nav-rail-btn-active, .nav-rail-btn-active:hover {
    background-color: #8B3647;
    background-image: none;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.4);
}
.nav-rail-btn .nav-lbl-zh {
    font-size: 11.5px;
    font-weight: bold;
    color: #8B949E;
}
.nav-rail-btn .nav-lbl-en {
    font-size: 9px;
    font-weight: bold;
    color: #555E68;
}
.nav-rail-btn:hover .nav-lbl-zh {
    color: #C9D1D9;
}
.nav-rail-btn:hover .nav-lbl-en {
    color: #8B949E;
}
.nav-rail-btn-active .nav-lbl-zh, .nav-rail-btn-active:hover .nav-lbl-zh {
    color: #FFFFFF;
}
.nav-rail-btn-active .nav-lbl-en, .nav-rail-btn-active:hover .nav-lbl-en {
    color: #FCE7EC;
}

/* 游戏模式指标 */
.gm-metric-label {
    font-size: 12px;
    color: #8B949E;
    font-weight: normal;
}
.gm-metric-value {
    font-size: 12px;
    font-weight: bold;
    color: #E6EDF3;
}

/* 游戏模式节点页 */
.nodes-top-bar {
    padding: 8px 16px;
    border-bottom: 1px solid #23282E;
    margin-bottom: 8px;
}

.pill-tab-btn {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 8px;
    padding: 3px 14px;
    min-height: 36px;
    transition: all 120ms ease;
}
.pill-tab-btn:hover {
    background-color: #202630;
    border-color: #384250;
}
.pill-tab-btn-active, .pill-tab-btn-active:hover {
    background-color: #8B3647;
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    border-color: #8B3647;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
.pill-tab-btn .pill-zh {
    font-size: 11px;
    font-weight: bold;
    color: #8B949E;
}
.pill-tab-btn .pill-en {
    font-size: 8.5px;
    color: #555E68;
}
.pill-tab-btn-active .pill-zh {
    color: #FFFFFF;
}
.pill-tab-btn-active .pill-en {
    color: #FCE7EC;
}
.pill-tab-badge {
    background-color: #232A33;
    color: #8B949E;
    border-radius: 5px;
    padding: 1px 5px;
    min-width: 14px;
    min-height: 16px;
    font-size: 10px;
    font-weight: bold;
}
button.pill-tab-btn.pill-tab-btn-active .pill-tab-badge, .pill-tab-btn-active .pill-tab-badge {
    background-color: rgba(255, 255, 255, 0.25);
    color: #FFFFFF;
}
button.pill-tab-btn:focus, .pill-tab-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
}

/* 出站模式开关 */
.outbound-mode-box {
    background-color: #16191E;
    border: 1px solid #2B333E;
    border-radius: 8px;
    padding: 2px;
}
.outbound-mode-btn {
    border: none;
    border-radius: 6px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
    padding: 2px 16px;
    min-width: 64px;
    min-height: 28px;
}
.outbound-mode-btn:hover {
    background-color: #232A33;
}
.outbound-mode-btn-active, .outbound-mode-btn-active:hover {
    background-color: #8B3647;
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.4);
}
button.outbound-mode-btn:focus, .outbound-mode-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
}
.outbound-mode-btn .mode-zh {
    font-size: 11px;
    font-weight: bold;
    color: #8B949E;
}
.outbound-mode-btn .mode-en {
    font-size: 8.5px;
    color: #555E68;
}
.outbound-mode-btn-active .mode-zh {
    color: #FFFFFF;
}
.outbound-mode-btn-active .mode-en {
    color: #FCE7EC;
}

/* 代理组卡片 */
.proxy-group-card {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 8px;
    margin-bottom: 8px;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.25);
}
.proxy-group-card-expanded {
    background-color: #252C35;
    border-color: #3D4857;
}
.proxy-group-header {
    min-height: 36px;
    padding: 4px 10px;
}
button.group-header-btn, .group-header-btn {
    background: transparent;
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 2px 4px;
    border-radius: 4px;
}
button.group-header-btn:hover, .group-header-btn:hover {
    background: transparent;
    background-color: rgba(255, 255, 255, 0.05);
    border: none;
    box-shadow: none;
}
button.group-header-btn:active, .group-header-btn:active {
    background: transparent;
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    box-shadow: none;
}
button.group-header-btn:focus, .group-header-btn:focus {
    outline: none;
    border: 1px solid #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
    background-color: rgba(229, 169, 60, 0.1);
}
.proxy-group-title {
    font-size: 12.5px;
    font-weight: bold;
    color: #FFFFFF;
}
.proxy-group-active-node {
    font-size: 11px;
    font-weight: bold;
    color: #C6D0DB;
}
.proxy-type-badge {
    background-color: #262D36;
    color: #7A9AB8;
    font-size: 9px;
    font-weight: bold;
    border-radius: 4px;
    padding: 1px 5px;
}
.mini-action-btn {
    border: 1px solid #2B333E;
    border-radius: 4px;
    background-color: #28303B;
    background-image: none;
    box-shadow: none;
    padding: 0;
    min-width: 24px;
    min-height: 24px;
    transition: all 80ms ease;
}
.mini-action-btn:hover {
    background-color: #343E4B;
    border-color: #404B59;
}
.mini-action-btn:active {
    background-color: #1D232B;
}
button.mini-action-btn:focus, .mini-action-btn:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 2px #E5A93C, 0 0 10px rgba(229, 169, 60, 0.6);
}

/* 代理节点卡片 */
button.proxy-node-card {
    background-color: #171B20;
    background-image: none;
    border: 1px solid #28303B;
    border-radius: 6px;
    box-shadow: none;
    padding: 4px 8px;
    min-height: 44px;
    transition: all 80ms ease;
}
button.proxy-node-card:hover {
    background-color: #222831;
    border-color: #36414E;
}
button.proxy-node-card.proxy-node-card-active,
button.proxy-node-card.proxy-node-card-active:hover {
    background-color: #8B3647;
    background-image: linear-gradient(to bottom, #8B3647 0%, #762D3C 100%);
    border-color: #8B3647;
    box-shadow: 0 2px 6px rgba(139, 54, 71, 0.4);
}
button.proxy-node-card:focus,
button.proxy-node-card.proxy-node-card-active:focus,
.proxy-node-card:focus {
    outline: none;
    border-color: #E5A93C;
    box-shadow: 0 0 0 3px #E5A93C, 0 0 14px rgba(229, 169, 60, 0.7);
}
button.proxy-node-card .proxy-node-name {
    font-size: 11px;
    font-weight: bold;
    color: #C6D0DB;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-name {
    color: #FFFFFF;
}
button.proxy-node-card .proxy-node-type-label {
    font-size: 9px;
    color: #76808C;
}
button.proxy-node-card.proxy-node-card-active .proxy-node-type-label {
    color: #E0B0B8;
}
.delay-pill {
    background-color: #23282F;
    border: 1px solid #303742;
    border-radius: 8px;
    padding: 1px 6px;
    font-size: 9px;
    font-weight: bold;
}
.delay-pill:hover {
    background-color: #333A44;
    border-color: #444E5C;
}
.delay-pill label {
    font-size: 9px;
    font-weight: bold;
    color: #8B949E;
}
.delay-pill.delay-good {
    background-color: rgba(25, 135, 84, 0.22);
    border-color: rgba(52, 211, 153, 0.35);
}
.delay-pill.delay-good label {
    color: #34D399;
}
.delay-pill.delay-medium {
    background-color: rgba(245, 158, 11, 0.22);
    border-color: rgba(251, 191, 36, 0.35);
}
.delay-pill.delay-medium label {
    color: #FBBF24;
}
.delay-pill.delay-bad {
    background-color: rgba(220, 53, 69, 0.24);
    border-color: rgba(248, 113, 113, 0.40);
}
.delay-pill.delay-bad label {
    color: #F87171;
}
.delay-pill.delay-testing {
    background-color: rgba(85, 116, 137, 0.25);
    border-color: rgba(137, 164, 184, 0.35);
}
.delay-pill.delay-testing label {
    color: #89A4B8;
}
button.proxy-node-card.proxy-node-card-active .delay-pill {
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}
button.proxy-node-card.proxy-node-card-active .delay-pill:hover {
    background-color: #F8EDEF;
    border-color: #F8EDEF;
}
button.proxy-node-card.proxy-node-card-active .delay-pill label {
    color: #8B3647;
    font-weight: bold;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-good label {
    color: #198754;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-medium label {
    color: #B47300;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-bad label {
    color: #DC3545;
}
button.proxy-node-card.proxy-node-card-active .delay-pill.delay-testing label {
    color: #557489;
}

/* 代理集合卡片 */
.proxy-provider-card {
    background-color: #1F242B;
    border: 1px solid #2B333E;
    border-radius: 8px;
    padding: 8px 12px;
    margin-bottom: 8px;
}
.proxy-provider-card-expanded {
    background-color: #252C35;
    border-color: #3D4857;
}
.provider-traffic-label {
    font-size: 10.5px;
    color: #89A4B8;
}
.provider-expire-label {
    font-size: 10.5px;
    color: #E5A93C;
}
.provider-traffic-bar trough {
    background-color: #262D36;
    border-radius: 3px;
}
.provider-traffic-bar progress {
    background-color: #557489;
    border-radius: 3px;
}
.provider-traffic-bar.provider-traffic-bar-high progress {
    background-color: #DC3545;
}

/* 运行指标标签 (暗色) */
.metric-label {
    font-size: 11px;
    color: #8B949E;
}
.metric-value {
    font-size: 11px;
    font-weight: bold;
    color: #FFFFFF;
}

/* 暗色滚动条 */
scrollbar trough {
    background-color: #171A1E;
}
scrollbar slider {
    background-color: #2F3946;
    border-radius: 4px;
}
scrollbar slider:hover {
    background-color: #435163;
}
.proxy-group-grid-wrap {
    background-color: #252C35;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}
.nodes-empty-box {
    background-color: transparent;
}
.nodes-empty-title {
    font-size: 16px;
    font-weight: bold;
    color: #EF4444;
}
.nodes-empty-sub {
    font-size: 13px;
    color: #8B949E;
}
dialog.msgbox-dialog, .msgbox-dialog, dialog.msgbox-dialog .dialog-vbox {
    background-color: #ECEAE4;
}
.msgbox-body-title {
    font-size: 13px;
    font-weight: bold;
    color: #2D3339;
}
.msgbox-body-desc {
    font-size: 12px;
    color: #7A828A;
}
.update-header-box {
    border-bottom: 1px solid #D8D4C8;
    padding: 14px 20px 12px 20px;
}
.update-notes-label {
    font-size: 12.5px;
    font-weight: 600;
    color: #22272D;
}
.update-changelog-card {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
}
.update-changelog-scroll {
    background-color: transparent;
    border: none;
}
.update-changelog-view,
.update-changelog-view text {
    background-color: transparent;
    color: #2D3138;
    font-size: 12.5px;
}
.msgbox-footer {
    background-color: transparent;
    border-top: 1px solid #D8D4C8;
    border-radius: 0px 0px 8px 8px;
    padding: 8px 16px;
}
button.msgbox-btn {
    border-radius: 10px;
    padding: 2px 12px;
    min-height: 26px;
    background-image: none;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
}
button.msgbox-btn label {
    color: #FFFFFF;
    font-weight: bold;
    font-size: 12px;
}
button.msgbox-btn label.btn-lbl-en {
    opacity: 0.85;
}
button.msgbox-btn image,
button.msgbox-btn:hover image,
button.msgbox-btn:active image,
button.msgbox-btn:hover label,
button.msgbox-btn:active label {
    color: #FFFFFF;
}
button.msgbox-btn-stop {
    background-color: #923D4D;
    border: 1px solid #752E3B;
}
button.msgbox-btn-stop:hover {
    background-color: #A24557;
}
button.msgbox-btn-keep {
    background-color: #527B5C;
    border: 1px solid #3F6146;
}
button.msgbox-btn-keep:hover {
    background-color: #5D8B68;
}
button.msgbox-btn-cancel {
    background-color: #B87B3B;
    border: 1px solid #94602B;
}
button.msgbox-btn-cancel:hover {
    background-color: #C78744;
}

.editor-header-prefix {
    font-size: 13.5px;
    font-weight: bold;
    color: #22272D;
}
/* 游戏模式共用弹窗样式 */
dialog.csd,
dialog.csd.morandi-dialog,
dialog.csd.msgbox-dialog {
    background-color: #ECEAE4;
    border-radius: 0px 0px 8px 8px;
}
dialog.csd .dialog-vbox,
dialog.csd .dialog-action-box,
dialog.csd .dialog-action-area,
dialog.csd.morandi-dialog .dialog-vbox,
dialog.csd.msgbox-dialog .dialog-vbox,
dialog.csd .msgbox-footer {
    background-color: transparent;
}
dialog.csd > decoration {
    background-color: transparent;
    border-radius: 8px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.28), 0 0 0 1px rgba(32, 28, 48, 0.18);
}
headerbar.dekisugi-titlebar,
headerbar.dekisugi-titlebar.titlebar,
headerbar.dekisugi-titlebar:backdrop,
headerbar.dekisugi-titlebar.titlebar:backdrop {
    background-color: #ECEAE4;
    background-image: none;
    color: #22272D;
    border: none;
    border-radius: 8px 8px 0px 0px;
    box-shadow: none;
    min-height: 30px;
    padding: 0px 0px 0px 10px;
    margin: 0px;
}
headerbar.dekisugi-titlebar.has-close-btn,
headerbar.dekisugi-titlebar.titlebar.has-close-btn,
headerbar.dekisugi-titlebar.has-close-btn:backdrop,
headerbar.dekisugi-titlebar.titlebar.has-close-btn:backdrop {
    border-radius: 8px 16px 0px 0px;
}
headerbar.dekisugi-titlebar .dekisugi-titlebar-label {
    font-size: 12px;
    font-weight: 500;
    color: #22272D;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn {
    min-width: 40px;
    min-height: 30px;
    padding: 0px;
    margin: 0px;
    border: none;
    border-radius: 0px;
    background-color: transparent;
    background-image: none;
    box-shadow: none;
}
headerbar.dekisugi-titlebar button.win-ctrl-btn:hover { background-color: #DFDDD5; }
headerbar.dekisugi-titlebar button.win-ctrl-btn:active { background-color: #D5D2C8; }
headerbar.dekisugi-titlebar button.win-ctrl-close,
headerbar.dekisugi-titlebar button.win-ctrl-close:backdrop {
    background-color: #ECEAE4;
    border-radius: 0px 8px 0px 0px;
}
headerbar.dekisugi-titlebar button.win-ctrl-close:hover,
headerbar.dekisugi-titlebar button.win-ctrl-close:hover:backdrop { background-color: #923D4D; color: #FFFFFF; }
headerbar.dekisugi-titlebar button.win-ctrl-close:active,
headerbar.dekisugi-titlebar button.win-ctrl-close:active:backdrop { background-color: #7D3241; color: #FFFFFF; }
dialog.csd.maximized,
dialog.csd.maximized > decoration,
dialog.csd.maximized .custom-dlg-footer,
dialog.csd.maximized headerbar.dekisugi-titlebar,
dialog.csd.maximized headerbar.dekisugi-titlebar.titlebar,
dialog.csd.maximized headerbar.dekisugi-titlebar.has-close-btn,
dialog.csd.maximized headerbar.dekisugi-titlebar.titlebar.has-close-btn,
dialog.csd.maximized headerbar.dekisugi-titlebar.has-close-btn:backdrop,
dialog.csd.maximized headerbar.dekisugi-titlebar.titlebar.has-close-btn:backdrop,
dialog.csd.maximized headerbar.dekisugi-titlebar button.win-ctrl-close { border-radius: 0px; }
.morandi-dialog,
dialog.morandi-dialog {
    background-color: #ECEAE4;
}
.custom-dlg-header {
    background-color: #ECEAE4;
    border-bottom: 1px solid #D8D4C8;
    padding: 8px 16px;
}
.custom-dlg-footer {
    background-color: transparent;
    border-top: 1px solid #D8D4C8;
    border-radius: 0px 0px 8px 8px;
    padding: 8px 16px;
}
.custom-card-divider {
    background-color: #EFECE4;
    min-height: 1px;
    margin: 1px 0px;
}
.morandi-dialog .editor-header-title {
    font-size: 14px;
    font-weight: bold;
    color: #22272D;
}
.morandi-dialog .editor-header-hint,
.morandi-dialog .field-label-zh,
.morandi-dialog .field-label-en {
    color: #465463;
}
.adv-field-label { font-size: 11.5px; font-weight: normal; color: #22272D; }
.code-editor-shell {
    background-color: #FFFFFF;
    border: 1px solid #D8D4C8;
    border-radius: 6px;
}
.code-editor-view,
.code-editor-view text {
    background-color: #FFFFFF;
    color: #2D3339;
    font-family: "JetBrains Mono", "Cascadia Mono", "Fira Code", "Noto Sans Mono", "DejaVu Sans Mono", monospace;
    font-size: 13px;
}
.code-editor-placeholder {
    color: #999DA4;
    font-family: "Noto Sans", "Noto Sans CJK SC", sans-serif;
    font-size: 10.5px;
    padding: 6px 8px;
}
.editor-status-msg { font-size: 11px; font-weight: 600; }
.editor-status-ok { color: #2E6A42; }
.editor-status-error { color: #923D4D; }
.editor-status-pos { font-size: 11px; font-family: monospace; color: #636A72; }
popover.flag-picker-popover {
    background-color: #FAF8F5;
    border: 1px solid #D8D4C8;
    border-radius: 8px;
}
.custom-import-card { background-color: #FFFFFF; border: 1px solid #D8D4C8; border-radius: 10px; padding: 10px; }
.role-seg-box { background-color: #EFECE4; border: 1px solid #D5D0C3; border-radius: 6px; padding: 2px; }
button.role-seg-btn { min-height: 20px; padding: 1px 8px; font-size: 10.5px; font-weight: bold; border-radius: 4.5px; }
button.role-seg-btn.role-seg-active { background-color: #923D4D; color: #FFFFFF; }
frame.custom-node-card { background-color: #FFFFFF; border: 1px solid #D8D4C8; border-radius: 8px; }
.custom-node-name { font-size: 12px; font-weight: bold; color: #22272D; }
.custom-node-sub { font-size: 10px; color: #6E747C; }
.custom-stats-lbl { font-size: 12px; font-weight: bold; color: #923D4D; }
button.role-pill-direct { background-color: #EFECE4; border-color: #D5D0C3; }
button.role-pill-entry { background-color: #E2EEF5; border-color: #ADC9DC; }
button.role-pill-exit { background-color: #F4E4E7; border-color: #D8B2BA; }
button.udp-pill-on { background-color: #E3F1E7; border: 1px solid #B7D8C1; color: #2F6F44; }
button.udp-pill-off { background-color: #E5E2D9; border: 1px solid #D1CCC0; color: #6B727A; }
.btn-custom-nodes { background-color: #527B5C; border: 1px solid #201C30; border-radius: 7px; padding: 0px 7px; min-height: 26px; }
.btn-custom-nodes label { color: #FFFFFF; }
.btn-custom-nodes .custom-btn-zh { font-size: 11px; font-weight: bold; color: #FFFFFF; }
.btn-custom-nodes label.custom-count-badge,
.custom-count-badge { background-color: #FFFFFF; color: #2E5238; border-radius: 99px; padding: 0px 5px; min-width: 18px; min-height: 16px; font-size: 10.5px; font-weight: bold; }
.btn-custom-nodes:disabled label.custom-count-badge,
.btn-custom-nodes:disabled .custom-count-badge { color: #8A919B; background-color: rgba(255, 255, 255, 0.55); }
button.btn-import-add { min-height: 31px; padding: 2px 12px; border-radius: 8px; }
button.btn-import-add label { font-size: 11.5px; font-weight: bold; color: #FFFFFF; }
switch.card-mini-switch { min-width: 30px; min-height: 16px; border-radius: 10px; }
switch.card-mini-switch slider { min-width: 12px; min-height: 12px; border-radius: 8px; margin: 1px; }
.override-block-chip { background-color: #465463; border: 1px solid #201C30; border-radius: 8px; padding: 3px 10px 3px 12px; min-height: 36px; }
.override-chip-lbl { font-size: 12.5px; font-weight: bold; color: #FFFFFF; }
.override-block-chip switch.override-block-switch { background-color: #6C7886; border: 1px solid rgba(255, 255, 255, 0.22); min-width: 36px; min-height: 20px; }
.override-block-chip switch.override-block-switch:hover { background-color: #7A8796; }
.override-block-chip switch.override-block-switch:checked { background-color: #5EA36E; border-color: rgba(255, 255, 255, 0.25); }
button.btn-repair { background-color: #B87B3B; border: 1px solid #201C30; border-radius: 8px; padding: 2px 12px; min-height: 26px; }
.adv-section-divider { background-color: #E2DFD8; min-height: 1px; margin: 2px 0px; }
button.eye-btn-closed { background-color: #527B5C; border: 1px solid #201C30; border-radius: 6px; }
button.eye-btn-open { background-color: #923D4D; border: 1px solid #201C30; border-radius: 6px; }
switch.green-switch:checked { background-color: #527B5C; border-color: #3F6146; }
"""


SVG_DASHBOARD = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2 5a2 2 0 0 1 2-2h6v18H4a2 2 0 0 1-2-2zm12-2h6a2 2 0 0 1 2 2v5h-8zm0 11h8v5a2 2 0 0 1-2 2h-6z"/></svg>'


SVG_NODES = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 36 36"><path fill="{COLOR}" d="M10.5 34.29L2 29.39v-9.81l8.5-4.9l8.5 4.9v9.81ZM4 28.23L10.5 32l6.5-3.77v-7.49L10.5 17L4 20.74Z"/><path fill="{COLOR}" d="m25.5 34.29l-8.5-4.9v-9.81l8.5-4.9l8.5 4.9v9.81ZM19 28.23L25.5 32l6.5-3.77v-7.49L25.5 17L19 20.74Z"/><path fill="{COLOR}" d="m18 21.32l-8.5-4.9V6.61l8.5-4.9l8.5 4.9v9.81Zm-6.5-6.06L18 19l6.5-3.75V7.77L18 4l-6.5 3.77Z"/><path fill="none" d="M0 0h36v36H0z"/></svg>'


SVG_WEBUI = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 6H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6m-7 1l9-9m-5 0h5v5"/></svg>'


SVG_UPDATE = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 11A8.1 8.1 0 0 0 4.5 9M4 5v4h4m-4 4a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/></svg>'


SVG_ADVANCED = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm7.4-1.5a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V20a2 2 0 0 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H4a2 2 0 0 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V4a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.604.852.997 1.51 1H20a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/></svg>'


SVG_LINK = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71m-.75 4.76a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>'


SVG_WRENCH = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>'


SVG_SHIELD_OFF = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.69 14a6.9 6.9 0 0 0 .31-2V5l-8-3-3.16 1.18M4.73 4.73 4 5v7c0 6 8 10 8 10a20.29 20.29 0 0 0 5.62-4.38M2 2l20 20"/></svg>'


SVG_TRASH = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 6h18M8 6V4h8v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m5 5v6m4-6v6"/></svg>'


SVG_EYE_OPEN = '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3" fill="none" stroke="{COLOR}" stroke-width="2"/></svg>'


SVG_EYE_CLOSED = '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17.94 17.94A10.9 10.9 0 0 1 12 19c-6.5 0-10-7-10-7a18.5 18.5 0 0 1 5.06-5.94M9.9 4.24A10.6 10.6 0 0 1 12 5c6.5 0 10 7 10 7a18.7 18.7 0 0 1-3.16 4.19M14.12 14.12a3 3 0 1 1-4.24-4.24M3 3l18 18"/></svg>'


SVG_GAMEPAD = '<svg xmlns="http://www.w3.org/2000/svg" width="21" height="21" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 12h4m-2-2v4m7-1h.01M18 11h.01M5.5 7h13A3.5 3.5 0 0 1 22 10.5l-1 6A3 3 0 0 1 18 19a2.8 2.8 0 0 1-2.2-1.1l-1.3-1.4h-5l-1.3 1.4A2.8 2.8 0 0 1 6 19a3 3 0 0 1-3-2.5l-1-6A3.5 3.5 0 0 1 5.5 7Z"/></svg>'


SVG_LIGHTNING = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="{COLOR}" d="M13 2L3 14h8l-2 8l10-12h-8z"/></svg>'


SVG_CHEVRON_DOWN = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="m6 9 6 6 6-6"/></svg>'


SVG_CHEVRON_UP = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="m18 15-6-6-6 6"/></svg>'


SVG_REFRESH = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24"><path fill="none" stroke="{COLOR}" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 11A8.1 8.1 0 0 0 4.5 9M4 5v4h4m-4 4a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/></svg>'


SVG_WIN_MINIMIZE = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path fill="none" stroke="{COLOR}" stroke-width="1.2" stroke-linecap="round" d="M2 6.5h8"/></svg>'


SVG_WIN_MAXIMIZE = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><rect x="2.1" y="2.1" width="7.8" height="7.8" rx="0.8" fill="none" stroke="{COLOR}" stroke-width="1.15"/></svg>'


SVG_WIN_RESTORE = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path fill="none" stroke="{COLOR}" stroke-width="1.1" stroke-linejoin="round" d="M3.8 3.8V2.1h6.1v6.1H8.2"/><rect x="2.1" y="3.8" width="6.1" height="6.1" rx="0.6" fill="none" stroke="{COLOR}" stroke-width="1.1"/></svg>'


SVG_WIN_CLOSE = '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path fill="none" stroke="{COLOR}" stroke-width="1.2" stroke-linecap="round" d="M2.5 2.5l7 7m0-7l-7 7"/></svg>'


_SVG_BTN_BOX_FRAME = '<rect x="2.25" y="2.25" width="15.5" height="15.5" rx="3.2" fill="none" stroke="{COLOR}" stroke-width="1.5"/>'


def _boxed_btn_svg(inner_markup):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">{_SVG_BTN_BOX_FRAME}{inner_markup}</svg>'


BOXED_BTN_ICON_SVGS = {
    "document-save-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M6.0 10.3l2.8 2.8 5.4-5.8"/>'),
    "object-select-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M6.0 10.3l2.8 2.8 5.4-5.8"/>'),
    "edit-undo-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="M8.5 6.2L5.7 8.8l2.8 2.6"/><path fill="none" stroke="{COLOR}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="M6.2 8.8h5.3a2.6 2.6 0 1 1 0 5.2H8.0"/>'),
    "folder-download-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M10.0 5.6v8.2m-3.5-3.5L10.0 14.0l3.5-3.7"/>'),
    "view-refresh-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" d="M14.0 9.3A4.1 4.1 0 0 0 6.8 7.3M6.3 5.7v2.2h2.2M6.0 10.7a4.1 4.1 0 0 0 7.2 2.0m.5 1.6v-2.2h-2.2"/>'),
    "media-playback-stop-symbolic": _boxed_btn_svg('<rect x="7" y="7" width="6" height="6" rx="1" fill="{COLOR}"/>'),
    "media-playback-start-symbolic": _boxed_btn_svg('<path fill="{COLOR}" d="M8.0 6.3l6.0 3.7-6.0 3.7z"/>'),
    "window-close-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" d="M6.8 6.8l6.4 6.4m0-6.4l-6.4 6.4"/>'),
    "appointment-soon-symbolic": _boxed_btn_svg('<circle cx="10" cy="10" r="4.3" fill="none" stroke="{COLOR}" stroke-width="1.5"/><path fill="none" stroke="{COLOR}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" d="M10 7.5v2.6l1.8 1.1"/>'),
    "software-update-available-symbolic": _boxed_btn_svg('<path fill="{COLOR}" d="M11.0 5.2L6.5 10.8h3.3l-0.8 4.0 4.5-5.6h-3.3z"/>'),
    "application-exit-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" d="M9.2 6.3H6.8v7.4h2.4M11.3 7.8l2.4 2.2-2.4 2.2M13.5 10H8.8"/>'),
    "list-add-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.8" stroke-linecap="round" d="M10 6.2v7.6M6.2 10h7.6"/>'),
    "document-new-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="M7.2 5.8h4.2l2.4 2.4v6.0H7.2zM11.4 5.8v2.4h2.4"/>'),
    "edit-clear-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.7" stroke-linecap="round" d="M6.8 6.8l6.4 6.4m0-6.4l-6.4 6.4"/>'),
    "starred-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.5" stroke-linejoin="round" d="M10 5.6l1.3 2.7 3.0.4-2.2 2.1.5 3.0-2.6-1.4-2.6 1.4.5-3.0-2.2-2.1 3.0-.4z"/>'),
    "network-transmit-receive-symbolic": _boxed_btn_svg('<path fill="none" stroke="{COLOR}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="M7.5 13.5V6.5m0 0L5.5 8.5m2-2l2 2m3-2v7m0 0l-2-2m2 2l2-2"/>'),
}


def _hex_to_rgb(hex_str):
    h = hex_str.lstrip("#")
    return tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))
