from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
)

_CSS = """
QDialog { background: #1e1e2e; }
QLabel#title { color: #f5c2e7; font-size: 15px; font-weight: bold; }
QTabWidget::pane { border: 1px solid #45475a; border-radius: 6px; top: -1px; }
QTabBar::tab {
    background: #252537; color: #a6adc8; padding: 7px 14px; margin-right: 2px;
    border: 1px solid #45475a; border-bottom: none;
    border-top-left-radius: 6px; border-top-right-radius: 6px;
}
QTabBar::tab:selected { background: #313244; color: #f5e0dc; }
QTextBrowser {
    background: #252537; color: #cdd6f4; border: none;
    font-family: "Microsoft YaHei"; font-size: 13px; padding: 10px 14px;
}
QPushButton {
    background: #313244; color: #cdd6f4; border: 1px solid #45475a;
    border-radius: 6px; padding: 5px 16px;
}
QPushButton:hover { background: #45475a; }
"""


def _page(html):
    return f'<body style="color:#cdd6f4;">{html}</body>'


_QUICK = _page("""
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">界面与入口</p>
<p>主窗口是一条 200×44 的悬浮条，<b>所有功能都在右键菜单里</b>。把窗口拖到屏幕边缘，可以开启「靠边自动隐藏」，鼠标移上去自动滑出。</p>
<p><b>系统托盘图标</b>（任务栏右下角，可能收在 <b>^</b> 折叠区里）：左键单击显示 / 隐藏主窗口，<b>右键弹出快捷菜单</b>——播放控制、播放模式、曲库、搜索下载、歌词窗口、用户手册、退出。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">常用操作</p>
<ul>
<li><b>播放</b>：右键 → ▶ 播放（上一首 / 播放暂停 / 下一首 / 最近播放 / 播放模式）。</li>
<li><b>歌词</b>：右键 → 👁 显示 → 歌词窗口，可调字号、颜色、透明度、置顶。</li>
<li><b>找歌</b>：右键 → 🔍 搜索下载。</li>
<li><b>管理本地歌曲</b>：右键 → 📚 曲库 → 打开曲库。</li>
</ul>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">科技感边框与蓝色光点</p>
<p>右键 → 👁 显示 → <b>科技感边框</b> 打开后，窗口四周会出现一圈圆角霓虹描边，右上角同时亮起一颗蓝色光点。光点有两种模式：</p>
<ul>
<li><b>静态</b>（默认）：光点固定在右上角，保持原有的呼吸明暗效果。</li>
<li><b>环绕</b>：播放歌曲时光点沿着霓虹边框顺时针移动，约 10 秒转一圈；<b>暂停时停在当前位置</b>，不会跳回起点；每转满一圈回到右上角起点时，会像星星一样闪一下（约 0.55 秒）。</li>
</ul>
<p>切换方式：右键 → 👁 显示 → <b>边框光点</b> → 静态 / 环绕，或托盘图标右键 → ✨ 边框光点。选择会记进 <code>config.json</code> 的 <code>neon_dot_mode</code>（<code>static</code> / <code>orbit</code>），下次启动保持。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">文件位置</p>
<p>下载的歌曲默认存到「下载目录」，文件名格式为 <code>歌手 - 歌名</code>；歌词同名保存为 <code>.lrc</code>。<br>
设置（下载目录、播放模式、窗口位置、各平台凭证等）存在程序同目录的 <code>config.json</code>；<b>曲库单独存 <code>library.json</code></b>，两者互不混杂。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">帮助</p>
<p>随时可从右键菜单进入「📖 帮助 → 用户手册」查看本手册。</p>
""")

_LIBRARY = _page("""
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">曲库是怎么来的</p>
<p>「曲库」读取的是你指定的文件夹：点「选择文件夹」选中目录后点「扫描」，程序会把目录里所有音频（mp3 / flac / wav / m4a / ogg）读进来。<br>
扫描是<b>增量</b>的：修改时间、文件大小都没变的歌直接复用上次的标签，只有新增/改动过的文件才会重新读标签，几百首的库第二次扫描通常不到 0.1 秒；同时会剔除磁盘上已经被删掉的记录。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">封面、分组、筛选</p>
<ul>
<li><b>封面列</b>：优先读音频内嵌封面，没有就找歌曲同目录的 <code>cover / folder / front / album</code> 图片，都没有则显示淡色音符占位。封面按 32px 缩略图分批加载，不会卡界面；底部「封面」按钮可一键关掉这一列。</li>
<li><b>分组</b>：顶部「分组」下拉选<b>按歌手</b>或<b>按专辑</b>，歌曲会按组聚在一起，相邻两组用交替底色区分；选「不分组」恢复普通排序。</li>
<li><b>筛选</b>：「歌手」「专辑」两个下拉可只看某个人/某张专辑，配合顶部过滤框（标题/歌手/专辑都能搜）一起用。</li>
</ul>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">列宽怎么调</p>
<p>把鼠标移到列头上「歌曲」和「歌手」之间的分隔线上，指针变成左右箭头后<b>按住左右拖</b>即可加宽/收窄歌曲列；
<b>双击</b>这条分隔线会按最长歌名自适应。宽度会自动记进 <code>library_title_width</code>，下次打开还是这个宽度。<br>
右键表格 → <b>列宽</b> 里也有「歌曲列自适应内容」「歌曲列恢复默认宽度」两项。歌手/专辑列始终平分剩余空间，
所以窗口拉宽时它们会变宽，歌曲列保持你设定的宽度。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">批量选择与删除</p>
<ol>
<li>勾选每行左侧的复选框（或点底部「全选」）；也可以用鼠标框选、Ctrl / Shift 多选后直接点「删除选中」。</li>
<li>点底部「删除选中(N)」或按 <b>Delete</b>，也可以在选中行上点右键。</li>
<li>弹窗里选处理方式：
  <ul>
  <li><b>移出曲库</b>：只删列表记录，磁盘文件保留。</li>
  <li><b>删除文件</b>：永久删除本地音频和同名 <code>.lrc</code>，需要二次确认，不可恢复。</li>
  </ul>
</li>
</ol>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">清空曲库</p>
<p>点「清空曲库」，同样有两种方式：</p>
<ul>
<li><b>仅清空列表</b>：列表变空，文件都在；下次「扫描」会把它们重新加回来。</li>
<li><b>清空并屏蔽</b>：清空列表，同时把这些歌加入屏蔽名单（<code>library_ignored</code>），以后扫描也不会再加回。</li>
</ul>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">当前播放的歌曲在曲库里怎么找</p>
<p>正在播放的那一行会被<b>整行高亮</b>（深蓝底 + 加粗白字），换歌时自动跟着变。</p>
<ul>
<li>打开曲库窗口时会自动滚动到这一行。</li>
<li>底部「定位当前」按钮：任何时候点它都会把当前播放滚动到中间；如果你在过滤框里把这首歌过滤掉了，点它会先自动清空过滤再定位。</li>
<li>右键 → 📚 曲库 → 「定位当前播放」：直接打开曲库并跳到这一行。</li>
<li>如果提示「不在曲库里」，说明这首来自搜索下载或已被移出曲库，文件还在但列表里没有它。</li>
</ul>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">想恢复被屏蔽的歌</p>
<p>关闭程序，编辑 <code>library.json</code>，把 <code>ignored</code> 数组里对应的路径删掉，再重新扫描即可。</p>
""")

_SEARCH = _page("""
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">五个平台能做什么</p>
<table cellpadding="6" style="border-collapse:collapse;">
<tr><td><b>平台</b></td><td><b>搜索</b></td><td><b>下载</b></td></tr>
<tr><td>网易云</td><td>可用</td><td>仅无版权限制的歌曲可下，会员曲会提示原因</td></tr>
<tr><td>酷狗</td><td>可用</td><td>免费曲可下；带「需付费」标记的会员曲下不了</td></tr>
<tr><td>酷我</td><td>可用，无需登录</td><td>128k mp3 直链，免登录、免签名，成功率最高</td></tr>
<tr><td>QQ音乐</td><td>可用，无需登录</td><td>搜索免登录；下载整曲需填 Cookie（uin + qm_keyst），按账号权益放行</td></tr>
<tr><td>汽水</td><td>可用，无需登录</td><td>走综合搜索 /search/all，免登录免签名；下载走分享页直链，能带歌词</td></tr>
</table>
<p>平台可以按需启用/停用，接口地址也能远程更新，详见手册的「音源管理」页。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">搜索结果里的「可下载」列</p>
<p>酷狗结果会提前标注 <b>需付费</b> 或 <b>可下</b>，避免下完才发现要会员。汽水结果不标注（能否下要看该曲在汽水的版权状态）。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">下载方式</p>
<ul>
<li>勾选若干首 → 点「下载」（不勾选时默认下载当前选中行，再没有就下载全部结果）→ 选保存目录。</li>
<li>批量下载结束后会弹出成功数量，若有失败会列出每首的原因。</li>
<li>双击某一行＝直接下载这一首。</li>
<li>批量下载是 <b>3 路并发</b>，进度按「已完成/总数」显示。</li>
</ul>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">列宽与横向滚动条</p>
<p>结果表格的「歌曲 / 歌手 / 专辑」三列都可以拖动列头分隔线左右调宽，<b>双击</b>分隔线按内容自适应；宽度会被记住。<br>
长标题不会再被挤成一团：内容比窗口宽时，表格底部自动出现横向滚动条；内容较窄时剩余空间补给「专辑」列，不会右侧留白。<br>
想恢复默认：右键表格 → <b>列宽</b> → 恢复。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">汽水「链接下载」</p>
<p>在汽水 App 里分享歌曲 → 复制链接（或「复制分享文案」整段），然后在搜索窗口点「链接下载」粘贴，例如：<br>
<code>https://music.douyin.com/qishui/share/track?track_id=6789508454059870209</code><br>
也可以只贴 <code>6789508454059870209</code>；<b>整段分享文案</b>直接粘也行，程序会自动找出 track_id。<br>
<b>支持一次多行</b>：一行一个链接/文案，粘完会按并发批量下载到指定目录。适合把别人分享的一批歌一次下完。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">常见失败原因</p>
<ul>
<li>「需要付费 / 会员」：平台版权限制，换平台或换其他版本（如翻唱、纯音乐版）。</li>
<li>「服务器返回网页而非音频」：直链过期，重新搜索一次通常能拿到新链接。</li>
<li>「版权限制：该曲在汽水不可播放」：这首在汽水没有版权，换歌。</li>
</ul>
""")

_QQ = _page(r"""
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">为什么需要 Cookie</p>
<p>QQ 音乐的<b>搜索不需要登录</b>，随便搜；但<b>下载整曲</b>必须带上你自己的登录 Cookie
（<code>uin</code> + <code>qm_keyst</code>），否则接口只会返回 30 秒试听片段。</p>
<p>凭证只证明「你是谁」，不会凭空给你会员：<b>会员曲 / 付费曲要看你账号本身有没有权益</b>。
你账号能在线播放的整曲，这里就能下载。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">三步拿到 Cookie</p>
<ol>
<li>浏览器打开 <code>y.qq.com</code>，登录自己的 QQ 音乐账号。</li>
<li>按 <b>F12</b> → <b>Application（应用）</b> → 左侧 <b>Cookies</b> → 选 <code>https://y.qq.com</code>。</li>
<li>找到 <code>uin</code> 和 <code>qm_keyst</code>（有的浏览器显示为 <code>qqmusic_key</code>），复制两个值拼成一行：<br>
<code>uin=123456789; qm_keyst=Q_H_L_xxxxxxxxxxxx</code></li>
</ol>
<p>也可以直接复制整条 <code>Cookie:</code> 请求头粘进来，程序会自动挑这两个字段。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">填进程序</p>
<ul>
<li>搜索窗口选「QQ音乐」后点右上角 <b>QQ 凭证</b>；或托盘菜单 / 右键 设置 → <b>🎵 QQ 音乐凭证</b>。</li>
<li>粘贴后点 <b>保存并测试</b>，程序会搜一首并试着解析整曲直链，三种结果：
  <ul>
  <li>✅ 凭证可用，已取到整曲直链</li>
  <li>⚠ 已登录，但该曲需会员 / 购买（凭证本身正常）</li>
  <li>⚠ Cookie 里没找到 uin / 未返回播放地址（失效，重新复制）</li>
  </ul>
</li>
<li>保存在 <code>config.json</code> 的 <code>qq_cookie</code> 字段，下次启动自动带上。</li>
</ul>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">能下与不能下</p>
<ul>
<li>✅ 免费曲：直接拿到 m4a / mp3 直链。</li>
<li>✅ 你已购买或会员期内的付费曲：服务端按你的权益放行。</li>
<li>❌ 你没买的付费曲：只给试听，程序明确提示，不会下到半首。</li>
<li>Cookie 一般能撑几周到几个月，失效后重新复制一次。</li>
</ul>
""")

_QISHUI = _page("""
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">填写凭证的步骤（可选，不填也能搜能下）</p>
<ol>
<li>在 Edge / Chrome 打开 <b>https://music.douyin.com</b>，扫码或手机号登录（sessionid 只存在于浏览器的登录态里）。</li>
<li>按下面的「方法一」用 F12 复制 <code>sessionid</code>（或「方法二」复制整串 Cookie）。</li>
<li>回到凭证窗口粘贴，点 <b>测试搜索</b> 看通道是否正常（输入会自动保存）。</li>
</ol>
<p><b>为什么不做「一键从浏览器读取」？</b>Windows 下 Chrome / Edge 运行时会独占锁定 Cookie 数据库，
外部程序（包括本程序）读不到；关掉浏览器能读，但流程并不比 F12 复制更快，所以这个按钮已移除，只保留手动方式。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">先说结论</p>
<p><b>搜汽水的歌不需要登录、不需要填任何凭证</b>：在搜索窗口选「汽水」，输入歌名直接搜就行。<br>
原理：/<code>luna/pc/search/track</code> 那个老接口确实要求 App 逐请求签名（<code>X-Helios</code> / <code>X-Medusa</code>），
但 <b>综合搜索接口 <code>/luna/pc/search/all</code> 免签名</b>（只要 <code>device_platform=web</code> + <code>pc_web</code> + 普通浏览器 UA），
返回的 <code>result_groups[].data[].entity.track</code> 就是歌曲列表，程序已改走这条路。<br>
下载同样免登录：走分享页 <code>_ROUTER_DATA</code> 的明文直链，还能顺带取歌词。</p>
<p>所以本页的 sessionid <b>是可选项</b>，留空一样能搜能下；它只在将来接入 App 端更高音质时会用到。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">这个输入框填什么</p>
<p>要填的是汽水音乐（抖音音乐）网页版的登录凭证 <code>sessionid</code>——一串很长的字母数字。<br>
它等价于你的登录态，<b>不要发给别人，也不要提交到 Git 仓库</b>。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">方法一：从浏览器 Cookie 面板取（推荐，最稳）</p>
<ol>
<li>用 Chrome 或 Edge 打开 <b>https://music.douyin.com</b>，点右上角登录（扫码 / 手机号）。确认已登录成功。</li>
<li>按 <b>F12</b> 打开开发者工具，切到 <b>Application（应用）</b> 面板。<br>
（中文版在顶部标签栏靠右，若窗口太窄会折叠进 <b>»</b> 里）</li>
<li>左侧找到 <b>Storage（存储）→ Cookies → https://music.douyin.com</b>。</li>
<li>在右侧列表里找 <b>Name</b> 为 <code>sessionid</code> 的那一行，双击 <b>Value</b> 列全选，Ctrl+C 复制。
  这一行通常标着 HttpOnly，属于正常现象。</li>
<li>回到播放器：右键 → <b>⚙ 设置 → 汽水登录凭证</b>，粘贴到输入框。</li>
<li>点 <b>保存并关闭</b>。想确认通道是否正常可以点 <b>测试搜索</b>：<br>
显示「✅ 汽水搜索正常」说明可以正常搜歌；<br>
显示「ℹ 这条通道这次没给数据」说明服务端临时风控，稍后重试或改用「链接下载」即可。</li>
</ol>
<p><b>小技巧</b>：在 Cookies 面板顶部的过滤框输入 <code>sessionid</code>，可以直接筛出这一行。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">方法二：复制整串 Cookie（含多个字段）</p>
<ol>
<li>同一页面按 F12，切到 <b>Network（网络）</b>，按 F5 刷新，点任意一条 <code>music.douyin.com</code> 的请求。</li>
<li>右侧 <b>Headers → Request Headers</b>，找到 <b>Cookie</b> 一整行，右键 Copy value。</li>
<li>粘到凭证窗口。输入里只要含 <code>=</code>，程序就会按「整串 Cookie」处理，不会被多加一层 <code>sessionid=</code> 前缀。</li>
</ol>
<p>整串形式长这样：<code>sessionid=xxxx; ttwid=yyyy; passport_csrf_token=zzzz</code></p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">方法三：手机 App 抓包（网页端取不到时）</p>
<ol>
<li>安卓手机装 Reqable / HttpCanary 之类抓包工具，按提示装上证书。</li>
<li>打开汽水音乐 App，随便播一首歌，在抓包结果里找 <code>api.qishui.com</code> 的请求。</li>
<li>查看请求头 <b>Cookie</b>，复制其中 <code>sessionid</code> 的值，转填到凭证窗口。</li>
</ol>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">注意事项</p>
<ul>
<li>只填值就行，程序会自动补上 <code>sessionid=</code>；粘整串也可以。</li>
<li>退出登录、换设备、长时间不活跃后，旧串会失效，需要重新复制一次。</li>
<li><b>输入即保存</b>：在输入框里改完内容，约 0.7 秒后自动写入配置；直接关窗口也不会丢，下次打开会自动回填。
  保存位置在窗口底部固定写着（程序目录的 <code>config.json</code>，字段名 <code>qishui_sessionid</code>）。</li>
<li>搜索返回 <b>「空响应」</b>时先重试一次：程序会依次试综合搜索（免签名）和老歌曲接口。两条都空多半是服务端临时风控，
  与 sessionid 新旧无关。<b>兜底</b>：用搜索窗口的 <b>「链接下载」</b> 粘分享链接 / 整段分享文案（支持一次多行批量）。</li>
<li>进阶里的 <code>X-Helios</code> / <code>X-Medusa</code>：如果你能从 F12（过滤 <code>search/track</code>）里复制到<b>当前请求</b>的这两个头，
  粘进来短时间可能可用；但它们通常是逐请求生成的，几分钟到几小时后又会失效，<b>不是长期方案</b>。</li>
<li>凭证以明文存在 <code>config.json</code> 里，别把这个文件传到公开仓库或发给他人。</li>
</ul>
""")

_FAQ = _page("""
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">搜索一直是 0 首</p>
<ul>
<li>汽水：综合搜索（免签名）正常都能出结果；两条通道都空时会弹窗给出选项——
  <b>链接下载</b>（粘分享文案，支持多行批量，实测可用，含歌词/时长）或 <b>改用酷我搜同名歌曲</b>。</li>
<li>网易云 / 酷狗 / QQ音乐：换个关键词（去掉「DJ版」「现场版」等后缀），或检查网络。</li>
</ul>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">搜索列表的列太窄/太宽，能调吗</p>
<p>能。拖动列头上的分隔线即可左右调宽（歌曲 / 歌手 / 专辑三列都可以），<b>双击</b>分隔线按内容自适应；
宽度会记住。内容比窗口宽时，表格底部会自动出现横向滚动条。右键 → 列宽 里也能一键恢复。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">提示「需付费 / 会员」</p>
<p>平台版权限制，客户端无法绕过。建议换平台搜同名歌曲，或找纯音乐 / 翻唱版本。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">点播放没声音、曲目时长显示 0:00</p>
<p>多是文件标签缺失或文件损坏。可以在曲库窗口点「扫描」重建，仍不行说明文件本身有问题。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">删掉的歌，扫描后又回来了</p>
<p>用「移出曲库」时会把该路径写入屏蔽名单（<code>library.json</code> 的 <code>ignored</code>），正常不会回来。若仍出现，检查是否用了「仅清空列表」而不是「清空并屏蔽」。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">歌词没显示 / 想要自动下载歌词</p>
<p><b>自动：</b>播放到没有 <code>.lrc</code> 的歌时，程序会在后台按「歌名 + 歌手」去网易云 / 酷狗 / QQ音乐找歌词，
匹配度 <b>≥80%</b> 才写进歌曲同目录的同名 <code>.lrc</code>，成功后托盘会弹一条「已自动下载歌词」并立刻显示。<br>
匹配度不够（比如泰语版、DJ 版、翻唱）时<b>不会乱写</b>，保持无歌词状态，避免张冠李戴。</p>
<p><b>手动：</b>右键 → ⚙ 设置 → <b>🎤 搜索/更换歌词</b>；三个入口都能进：主窗口右键菜单、托盘菜单「🎤 搜索歌词」、歌词窗口右键 → 🎤 歌词 → 搜索 / 更换歌词。<br>
窗口里会按匹配度列出三个平台的候选，选中即可预览带时间轴的歌词，确认后点「下载并应用」，
覆盖歌曲目录里的同名 <code>.lrc</code>。匹配度低于 60% 时会再问一次是否保存。</p>
<p><b>不想要自动歌词：</b>右键 → ⚙ 设置 → 取消勾选「自动下载缺失歌词」。</p>
<p><b>一次补齐整个曲库：</b>右键 → 🎤 批量补齐缺失歌词…（歌词窗口右键、曲库窗口右键、托盘菜单三个入口都有）。
程序会先把曲库里所有没有同名 <code>.lrc</code> 的歌筛出来，再逐首按 ≤80% 门槛搜索下载，进度条显示第几首、当前歌名和已补数量，中途可点「取消」，已下载的不会丢。<br>
结束后底部「失败清单」列出没能补上的歌和原因（如「最佳匹配仅 25%」「候选都没有可用时间轴」），
<b>双击任意一行</b>就能打开手动搜索，自己挑版本下到歌曲目录；也支持在列表里选中后点「手动搜索选中项」或「打开所在文件夹」。<br>
网易云短时间大量请求会被限流，所以按顺序逐首处理；实测 8 首约 44 秒。串烧、纯音乐、DJ 混音这类本来就没有带时间轴歌词的歌，只会进失败清单，程序不会乱写。</p>
<p><b>封面</b>：程序不写封面，缺封面时窗口里显示默认图标，不影响播放。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">边框上的蓝色光点不转圈</p>
<p>先确认已打开「科技感边框」，再到 👁 显示 → 边框光点 里把模式切到 <b>环绕</b>（默认是静态）。<br>
环绕只在<b>正在播放</b>时前进，暂停或没在放歌时它停在原处不动；这是设计如此，不是卡住。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">托盘图标右键没有菜单</p>
<p>先确认程序仍在运行（托盘图标存在）。若图标被系统收进 <b>^</b> 折叠区，展开后右键即可。<br>
Windows 11 还需在「设置 → 个性化 → 任务栏 → 系统托盘图标」里把本程序设为显示，否则图标只在折叠区。<br>
若右键仍无反应，可双击托盘图标唤出主窗口，用主窗口的右键菜单完成同样操作。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">关掉程序再打开，会接着上次那首放吗</p>
<p>会。程序记录「上次播放的文件 + 播放进度」，重启后自动把这首歌装回去，进度条停在上次的位置，<b>但不会自动出声</b>——按 ▶ 就从上次的秒数继续。<br>
换歌、暂停、每播放 10 秒都会写一次进度，所以就算直接关掉进程/断电，最多也只回退 10 秒；如果上次是放到结尾，下次会从 0:00 开始。<br>
同时会按曲库顺序恢复播放列表，所以重启后 ⏮ / ⏭ 立刻可用。文件被删除或改名时，则会退回「准备就绪」状态。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">窗口跑到屏幕外了</p>
<p>程序会记住上次位置。删掉 <code>config.json</code> 里的 <code>main_window_x / main_window_y</code>，重启即可回到默认位置。</p>
<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">配置在哪、能不能备份</p>
<p>程序同目录有两个文件：<code>config.json</code> 存设置（下载目录、播放模式、窗口位置、汽水凭证等），<code>library.json</code> 存曲库（<code>songs</code> 歌曲列表 + <code>ignored</code> 屏蔽名单）。
分别复制这两个文件即可备份/迁移；换机器时把两个都带上，曲库和设置都能还原。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">歌词逐字高亮（卡拉 OK）</p>
<p>歌词窗口默认开启逐字填充：当前这一行按"从本行开始到下一行开始"的时间线性推进，唱到哪个字就亮到哪个字，
未唱部分用普通色、已唱部分用高亮色（默认金色，可在右键菜单改）。<br>
想关掉就和普通歌词一样整行高亮：在歌词窗口上点右键 → 🎤 歌词 → 取消勾选「逐字高亮（卡拉 OK）」；状态记进 <code>lyric_karaoke</code>。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">版本、更新与日志</p>
<p>当前版本显示在托盘菜单「🧾 运行日志（v1.x.x）」这一项里。<b>检查更新</b>在两处：主窗口右键 → 📖 帮助 → 检查更新，或托盘菜单 → 🔄 检查更新。<br>
程序启动时也会在后台静默查一次 GitHub 最新 Release（一天一次，失败不打扰），发现新版本会提示并可直接打开下载页。</p>
<p>所有异常都会写进程序同目录的 <code>azplayer.log</code>（超过 1MB 自动滚动为 <code>azplayer.log.1</code>）。
遇到闪退、报错、功能没反应，先看这个文件；托盘菜单「🧾 运行日志」可以直接打开它。</p>

<p style="margin:20px 0 8px 0; color:#f5c2e7; font-size:14px; font-weight:bold;">为什么第二次双击没反应</p>
<p>程序限制<b>同一台电脑只运行一个实例</b>。如果它已经在运行（包括缩到托盘里），再双击 exe 不会开出第二个，
而是把已经在跑的那个窗口叫到前台。想真正重开，先右键托盘图标 → 退出。</p>
""")


_VIDEO = _page(r"""
<h3>怎么打开视频</h3>
<p>三个入口：主窗口右键 → <b>🎬 打开视频…</b>；托盘菜单 → <b>🎬 打开视频…</b>；
或者直接把视频文件<b>拖到主窗口上</b>（拖音频则是换歌播放）。<br>
也可以用命令行/文件关联打开：<code>Az-Player-J.exe "D:\video.mp4"</code>。</p>
<p>视频在<b>独立弹窗</b>里播放，不会挤压 200×44 的迷你条。打开视频时会自动暂停正在放的歌，避免两路声音叠在一起。
支持 mp4 / mkv / avi / mov / flv / wmv / ts / webm / rmvb / mpg 等常见格式与内嵌字幕、多音轨。</p>

<h3>操作方式</h3>
<ul>
<li><b>空格</b> 播放 / 暂停，<b>F</b> 或双击画面 全屏，<b>Esc</b> 退出全屏 / 关闭窗口</li>
<li><b>← / →</b> 后退 / 前进 5 秒，<b>↑ / ↓</b> 音量加减，<b>M</b> 静音</li>
<li>底部控制条：进度拖动、音量、倍速（0.5x~2.0x）、打开、置顶、全屏</li>
<li>窗口大小、位置、音量和倍速都会记住，下次打开沿用</li>
</ul>

<h3>提示「需要视频组件」怎么办</h3>
<p>播放内核是 libVLC，需要一份运行库，程序按以下顺序查找：<br>
1) 环境变量 <code>AZPLAYER_VLC_DIR</code>；<br>
2) 程序目录下的 <code>libvlc\win-x64</code>（便携包，推荐）；<br>
3) <code>%LOCALAPPDATA%\AzPlayerJ\libvlc</code>；<br>
4) 已安装的 VLC 播放器（64 位）。</p>
<p>最省事的是把 <b>libvlc 便携包</b>解压到程序目录，形成：<br>
<code>Az-Player-J.exe</code> + <code>libvlc\win-x64\libvlc.dll</code> + <code>libvlc\win-x64\plugins\</code><br>
放好后无需设置，重启程序即可。也可以直接安装 VLC 3.x 64 位，程序会自动识别。</p>
<p><b>只放音乐不放视频？</b>不装 libVLC 也能正常用，只有点「打开视频」时才会提示缺组件，其余功能不受影响。</p>
""")


_SOURCES = _page(r"""
<h3>五个音源</h3>
<ul>
<li><b>网易云</b>：官方公开接口，免费曲可直接下；版权曲会返回「需会员」。</li>
<li><b>酷狗</b>：移动端播放接口，免费曲直链可下；付费/会员曲会被拦。</li>
<li><b>酷我</b>：搜索走老版搜索接口，播放地址走 convert_url 接口，<b>无需登录</b>，
128k mp3 直链基本都能下（目前五个平台里下歌成功率最高）。</li>
<li><b>QQ音乐</b>：搜索免登录；下载整曲要在「QQ 音乐凭证」里填登录 Cookie
（uin + qm_keyst），按账号权益放行——会员曲只要你自己有会员就能下。</li>
<li><b>汽水</b>：搜索走综合搜索接口 <code>/luna/pc/search/all</code>，<b>免登录、免签名</b>；
下载走分享页明文直链，同样不需要登录。凭证是可选项。</li>
</ul>

<h3>音源管理窗口</h3>
<p>入口：托盘菜单 → <b>🎛 音源管理</b>；或主窗口右键 → <b>设置 → 🎛 音源管理</b>；
搜索窗口右上角也有 <b>音源</b> 按钮。</p>
<ul>
<li><b>启用/停用</b>：勾选后才会出现在搜索窗口的平台下拉框里。</li>
<li><b>测试全部</b>：对每个勾选的平台搜一首，并试着解析首条结果的下载直链。<br>
显示「✅ 可用 · 直链正常」才是真的能下；只有搜索结果、解析不到直链的会标 ⚠。</li>
<li><b>更新接口规则</b>：从 GitHub 拉最新的接口地址清单（<code>rules/sources.json</code>），
保存到本地 <code>rules_cache.json</code>，下次启动沿用。</li>
<li><b>汽水凭证</b>：可选。粘贴 sessionid 或整串 Cookie，点「测试搜索」试搜一首（不填也能搜能下）。</li>
</ul>

<h3>规则自动更新能修什么、不能修什么</h3>
<p>能修：<b>接口地址、参数、域名变了</b>（例如某个平台换了搜索地址、播放地址）。
这类问题只要仓库里改一行，用户点一次「更新接口规则」就好，不用重新装程序。</p>
<p>修不了：<b>签名算法 / 加密参数</b>变了（汽水的 X-Medusa、QQ 音乐的 vkey 这类）。
这需要重新逆向代码，只能等新版本。所以「完全自动自我修复」并不现实，
本程序做到的是：规则可远程更新 + 一键自检 + 明确的失败原因，让人一眼看出问题在哪。</p>

<h3>失败原因怎么看</h3>
<ul>
<li>「接口返回 HTTP 4xx/5xx」：地址或风控变了 → 先点「更新接口规则」。</li>
<li>「需付费/会员」：平台版权限制，换平台搜同一首歌。</li>
<li>「返回格式无法解析」：接口结构变了，属于需要改代码的情况。</li>
</ul>
""")


class HelpDialog(QDialog):
    """用户手册：帮助 → 用户手册。"""

    SECTIONS = [
        ("quick", "快速上手", _QUICK),
        ("library", "曲库管理", _LIBRARY),
        ("search", "搜索与下载", _SEARCH),
        ("sources", "音源管理", _SOURCES),
        ("video", "视频播放", _VIDEO),
        ("qishui", "汽水凭证", _QISHUI),
        ("qq", "QQ 音乐凭证", _QQ),
        ("faq", "常见问题", _FAQ),
    ]

    def __init__(self, parent=None, section=None):
        super().__init__(parent)
        self.setWindowTitle("用户手册 - Az-Player-J")
        self.resize(760, 580)
        self.setStyleSheet(_CSS)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)

        head = QHBoxLayout()
        title = QLabel("Az-Player-J 用户手册")
        title.setObjectName("title")
        head.addWidget(title)
        from core.updater import __version__

        ver = QLabel(f"v{__version__}")
        ver.setStyleSheet("color:#a6adc8; font-size:12px; padding-left:8px;")
        head.addWidget(ver)
        head.addStretch()
        layout.addLayout(head)

        self._tabs = QTabWidget()
        self._pages = {}
        for key, name, html in self.SECTIONS:
            browser = QTextBrowser()
            browser.setOpenExternalLinks(True)
            browser.document().setDefaultStyleSheet(
                "h3 { margin: 18px 0 6px 0; font-size: 14px; color: #f5c2e7; }"
                "p { margin: 6px 0; line-height: 165%; }"
                "ul, ol { margin: 4px 0 4px 0; }"
                "li { margin: 5px 0; line-height: 160%; }"
                "code { color: #f9e2af; }"
                "b { color: #f5e0dc; }"
                "table { border: 1px solid #45475a; }"
                "td { padding: 5px 12px; border-bottom: 1px solid #313244; }"
            )
            browser.setHtml(html)
            browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self._tabs.addTab(browser, name)
            self._pages[key] = browser
        layout.addWidget(self._tabs, 1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self._btn_cred = QPushButton("打开汽水凭证设置")
        self._btn_cred.clicked.connect(self._open_cred)
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        bottom.addWidget(self._btn_cred)
        bottom.addWidget(btn_close)
        layout.addLayout(bottom)

        self.goto(section or "quick")

    def goto(self, key):
        for i, (k, _name, _html) in enumerate(self.SECTIONS):
            if k == key:
                self._tabs.setCurrentIndex(i)
                self._pages[k].verticalScrollBar().setValue(0)
                return

    def _open_cred(self):
        from ui.qishui_dialog import QishuiDialog

        QishuiDialog(self).exec()
