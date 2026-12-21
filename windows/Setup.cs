// Windows x64, .NET Framework 4.8. The release ZIP is embedded by build.ps1.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("FORM Studio")]
[assembly: AssemblyVersion("0.4.3.0")]

sealed class Studio : Form
{
    static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "FORM");
    static readonly string Install = Path.Combine(Home, "Studio-0.4.3");
    static readonly string App = Path.Combine(Install, "FORM");
    static readonly string SystemDir = Environment.SystemDirectory;
    static readonly Regex Endpoint = new Regex(@"^http://127\.0\.0\.1:[0-9]{1,5}/[a-f0-9]{48}$");
    readonly Label title = new Label(), note = new Label();
    readonly ProgressBar progress = new ProgressBar();
    readonly Button primary = new Button(), secondary = new Button();
    readonly bool test;
    volatile Process child;
    volatile bool closing;
    volatile string url;
    string stage, errorHint;
    int result = 1;

    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool first;
        using (var gate = new Mutex(true, @"Local\FORM.Studio.Setup", out first))
        {
            if (!first) {
                MessageBox.Show("이미 FORM을 실행 중입니다. 작업 표시줄에서 FORM 창을 선택하세요.", "FORM");
                return 1;
            }
            using (var window = new Studio(args.Length == 1 && args[0] == "--self-test")) {
                Application.Run(window);
                return window.result;
            }
        }
    }

    Studio(bool selfTest)
    {
        test = selfTest;
        Text = "FORM Studio  ·  Windows";
        Font = new Font("Malgun Gothic", 10f);
        BackColor = Color.FromArgb(247, 248, 245);
        ForeColor = Color.FromArgb(25, 44, 40);
        ClientSize = new Size(566, 294);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        var brand = new Label { Text = "FORM    /    STUDIO                                      0.4.3    ·    LOCAL AI", ForeColor = Color.FromArgb(42, 95, 81) };
        brand.SetBounds(26, 22, 510, 26);
        title.Font = new Font(Font.FontFamily, 15f, FontStyle.Bold);
        title.SetBounds(24, 60, 520, 40);
        progress.SetBounds(28, 112, 508, 9);
        note.SetBounds(25, 141, 515, 83);
        primary.SetBounds(380, 232, 157, 40);
        secondary.SetBounds(26, 232, 192, 40);
        primary.BackColor = Color.FromArgb(23, 74, 62);
        primary.ForeColor = Color.White;
        primary.FlatStyle = FlatStyle.Flat;
        secondary.FlatStyle = FlatStyle.Flat;
        Controls.AddRange(new Control[]{brand,title,progress,note,primary,secondary});
        primary.Click += delegate { if (url != null) OpenStudio(); else BeginSetup(true); };
        secondary.Click += delegate { if (primary.Visible && url == null) BeginSetup(false); else Close(); };
        Shown += delegate { BeginSetup(true); };
    }

    void Display(string heading, string message, int percent)
    {
        if (closing) return;
        if (test) Console.WriteLine(heading);
        BeginInvoke((Action)delegate {
            title.Text = heading;
            note.Text = message;
            progress.Style = percent == 0 ? ProgressBarStyle.Marquee : ProgressBarStyle.Continuous;
            progress.Value = percent;
        });
    }

    static bool HasBlender(string folder)
    {
        return File.Exists(Path.Combine(folder,"blender.exe")) &&
            File.Exists(Path.Combine(folder,@"5.2\python\bin\python.exe"));
    }

    void Unpack()
    {
        if (File.Exists(Path.Combine(App,"start.py")) && File.Exists(Path.Combine(App,"View.html"))) return;
        Directory.CreateDirectory(Home);
        var tmp = Directory.CreateDirectory(Path.Combine(Home,"app-" + Guid.NewGuid().ToString("N")));
        using (var blob = Assembly.GetExecutingAssembly().GetManifestResourceStream("FORM.zip"))
        using (var archive = new ZipArchive(blob, ZipArchiveMode.Read))
            archive.ExtractToDirectory(tmp.FullName);
        Directory.Move(tmp.FullName, Install);
    }

    string blender;
    void Run(string file, string args, bool serve)
    {
        var info = new ProcessStartInfo(file, args) {
            WorkingDirectory = App, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        info.EnvironmentVariables["OMP_WAIT_POLICY"] = "PASSIVE";
        info.EnvironmentVariables["KMP_BLOCKTIME"] = "0";
        if (blender != null) info.EnvironmentVariables["FORM_BLENDER"] = Path.Combine(blender, "blender.exe");
        using (var proc = new Process { StartInfo = info }) {
            proc.OutputDataReceived += (s,e) => {
                var line = e.Data;
                if (line == null || closing) return;
                if (serve && url == null && Endpoint.IsMatch(line)) {
                    url = line;
                    BeginInvoke((Action)Ready);
                } else if (!serve && line.StartsWith("[")) {
                    var m = Regex.Match(line, @"^\[(\d+)/(\d+)\] (.+)$");
                    if (m.Success) Display("3 / 4    로컬 AI 모델 받는 중", line + "\n큰 파일은 시간이 걸립니다. 중단해도 다시 실행하면 이어받습니다.", 0);
                } else if (line == "Checking offline inference...") {
                    Display("3 / 4    로컬 AI 작동 확인 중", "테스트 이미지를 이 컴퓨터에서 생성하고 있습니다.\nCPU에서는 수 분 이상 걸릴 수 있습니다.", 0);
                } else if (line == "FORM_AI_READY" && test) Console.WriteLine("PASS reuse verified weights");
            };
            proc.ErrorDataReceived += (s,e) => {
                var line = e.Data ?? "";
                if (line.Contains("Insufficient memory")) errorHint = "설치된 메모리가 12 GiB 미만입니다. AI 없이 열 수 있습니다.";
                if (line.Contains("Insufficient space")) errorHint = "사용자 드라이브에 25 GiB 이상 여유 공간을 확보하세요.";
                if (line.Contains("mismatch") || line.Contains("unexpected contents")) errorHint = "다운로드 파일의 무결성을 확인할 수 없습니다. 원본 파일은 보존했습니다.";
                if (line.Contains("unmanaged folder")) errorHint = "기존 사용자 지정 AI 폴더가 있어 덮어쓰지 않았습니다.";
                if (line.Contains("curl:")) errorHint = "파일 다운로드에 실패했습니다. 인터넷 연결과 디스크 공간을 확인하세요.";
                if (test && line.Length > 0 && !line.Contains("http") && !line.Contains("%")) Console.Error.WriteLine(line);
            };
            if (closing) return;
            proc.Start();
            child = proc;
            if (closing) StopChild();
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
            proc.WaitForExit();
            child = null;
            if (proc.ExitCode != 0 || (serve && url == null))
                throw new IOException("Exit " + proc.ExitCode);
        }
    }

    async void BeginSetup(bool ai)
    {
        secondary.Visible = true;
        primary.Visible = false;
        secondary.Text = "취소";
        url = null;
        errorHint = null;
        try {
            await Task.Run(delegate {
                stage = "FORM 설치";
                Display("1 / 4    FORM 준비 중", "첫 실행 시 Blender와 AI 모델 약 7.3 GB, 전용 실행 환경을 받습니다.\n이미 받은 파일은 확인 후 다시 사용합니다.", 12);
                Unpack();
                if (closing) return;
                stage = "Blender 설치";
                blender = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"Blender Foundation\Blender 5.2");
                if (!HasBlender(blender)) {
                    blender = Path.Combine(Home,"blender-5.2.6-windows-x64");
                    if (!HasBlender(blender)) {
                        Display("2 / 4    Blender 설치 중", "Blender 5.2를 내려받아 확인합니다. 약 406 MB\n설치 후 로컬 AI 준비가 자동으로 이어집니다.", 0);
                        Run(Path.Combine(SystemDir, "cmd.exe"), "/d /c get-blender.cmd", false);
                        if (!HasBlender(blender)) throw new IOException();
                    }
                }
                var python = Path.Combine(blender, @"5.2\python\bin\python.exe");
                if (ai && !closing) {
                    stage = "로컬 AI 설치";
                    Display("3 / 4    로컬 AI 환경 확인 중", "최초 설치에는 인터넷과 여유 공간 25 GiB를 권장합니다.\nPython, SDXL, ControlNet을 준비합니다.", 0);
                    Run(python, "-EsB -X utf8 -u setup_ai.py --accept --reuse", false);
                }
                if (closing) return;
                stage = "FORM 실행";
                Display("4 / 4    스튜디오 여는 중", "이 컴퓨터에서만 접속할 수 있는 화면을 준비합니다.", 95);
                aiEnabled = ai;
                Run(python, "-EsB -X utf8 -u start.py --headless", true);
            });
            if (test) Close();
            else if (!closing) throw new IOException("Server exited");
        } catch (Exception ex) {
            if (closing) return;
            if (test) { Console.Error.WriteLine(stage + " " + ex); result = 1; Close(); return; }
            url = null;
            title.Text = stage + " 중 문제가 생겼습니다";
            progress.Style = ProgressBarStyle.Continuous;
            note.Text = (errorHint ?? "인터넷, 디스크 여유 공간과 파일 접근 권한을 확인하세요.") + "\n" + ex.Message;
            primary.Text = "다시 시도";
            primary.Visible = true;
            secondary.Text = "AI 없이 열기";
            secondary.Visible = stage == "로컬 AI 설치";
        }
    }

    bool aiEnabled;
    void Ready()
    {
        if (closing) return;
        if (test) {
            try {
                using (var web = new WebClient { Proxy = null }) {
                    if (!web.DownloadString(url).Contains("3840,32,photo")) throw new IOException("Viewer missing");
                }
                result = 0;
                Console.WriteLine("PASS FORM window, local server and Photo AI viewer");
            } catch (Exception ex) { Console.Error.WriteLine(ex.GetType().Name); result = 1; }
            child.StandardInput.WriteLine("q");
            return;
        }
        result = 0;
        title.Text = aiEnabled ? "로컬 AI가 준비되었습니다" : "기본 렌더 모드로 열었습니다";
        progress.Style = ProgressBarStyle.Continuous;
        progress.Value = 100;
        note.Text = "브라우저에서 내 모델 선택을 눌러 SKP를 여세요.\n작업하는 동안 이 창을 열어 두세요.";
        secondary.Text = "FORM 종료";
        primary.Text = "브라우저 열기";
        primary.Visible = true;
        OpenStudio();
    }

    void OpenStudio()
    {
        try { Process.Start(new ProcessStartInfo(url + (aiEnabled ? "#studio-ai" : "")) { UseShellExecute = true }); }
        catch { note.Text = "기본 브라우저를 열 수 없습니다. Windows 기본 브라우저 설정을 확인하고 다시 시도하세요."; }
    }

    void StopChild()
    {
        var p = child;
        try {
            if (p == null || p.HasExited) return;
            if (url != null) {
                p.StandardInput.WriteLine("q");
                if (p.WaitForExit(2500)) return;
            }
            using (var kill = Process.Start(new ProcessStartInfo(Path.Combine(SystemDir, "taskkill.exe"), "/PID " + p.Id + " /T /F") {
                UseShellExecute = false, CreateNoWindow = true
            })) kill.WaitForExit(5000);
        } catch (InvalidOperationException) { }
        catch (IOException) { }
    }
    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (!test && child != null && MessageBox.Show(url == null ?
            "진행 중인 설치를 중지할까요?" : "진행 중인 렌더링도 중지됩니다. FORM을 종료할까요?",
            "FORM", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) {
            e.Cancel = true;
            return;
        }
        closing = true;
        StopChild();
        base.OnFormClosing(e);
    }
}
