using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

internal static class Program
{
    [DllImport("kernel32.dll")]
    private static extern IntPtr GetConsoleWindow();

    [DllImport("user32.dll")]
    private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    private static string QuoteArg(string arg)
    {
        if (string.IsNullOrEmpty(arg))
        {
            return "\"\"";
        }
        bool needsQuotes = false;
        foreach (char c in arg)
        {
            if (char.IsWhiteSpace(c) || c == '"')
            {
                needsQuotes = true;
                break;
            }
        }
        if (!needsQuotes)
        {
            return arg;
        }
        var sb = new StringBuilder();
        sb.Append('"');
        int backslashes = 0;
        foreach (char c in arg)
        {
            if (c == '\\')
            {
                backslashes++;
            }
            else if (c == '"')
            {
                sb.Append('\\', backslashes * 2 + 1);
                sb.Append('"');
                backslashes = 0;
            }
            else
            {
                if (backslashes > 0)
                {
                    sb.Append('\\', backslashes);
                    backslashes = 0;
                }
                sb.Append(c);
            }
        }
        if (backslashes > 0)
        {
            sb.Append('\\', backslashes * 2);
        }
        sb.Append('"');
        return sb.ToString();
    }

    private static int Main(string[] args)
    {
        string exePath = Process.GetCurrentProcess().MainModule.FileName;
        string rootDir = Path.GetDirectoryName(Path.GetFullPath(exePath));
        string runtimeDir = Path.Combine(rootDir, "runtime");
        string mainPy = Path.Combine(rootDir, "app", "main.py");

        bool guiMode = args.Length == 0;
        string pythonExe = Path.Combine(runtimeDir, guiMode ? "pythonw.exe" : "python.exe");
        if (!File.Exists(pythonExe))
        {
            pythonExe = Path.Combine(runtimeDir, "python.exe");
        }

        if (!File.Exists(pythonExe))
        {
            Console.Error.WriteLine("Missing portable Python runtime: " + pythonExe);
            return 2;
        }
        if (!File.Exists(mainPy))
        {
            Console.Error.WriteLine("Missing application entry script: " + mainPy);
            return 2;
        }

        if (guiMode)
        {
            IntPtr hWnd = GetConsoleWindow();
            if (hWnd != IntPtr.Zero)
            {
                ShowWindow(hWnd, 0);
            }
        }

        var argBuilder = new StringBuilder();
        argBuilder.Append(QuoteArg(mainPy));
        for (int i = 0; i < args.Length; i++)
        {
            argBuilder.Append(' ');
            argBuilder.Append(QuoteArg(args[i]));
        }

        var psi = new ProcessStartInfo
        {
            FileName = pythonExe,
            Arguments = argBuilder.ToString(),
            WorkingDirectory = guiMode ? rootDir : Environment.CurrentDirectory,
            UseShellExecute = false,
            CreateNoWindow = guiMode,
        };
        psi.EnvironmentVariables["UESTC_ENERGY_ROOT"] = rootDir;
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";

        using (Process proc = Process.Start(psi))
        {
            if (proc == null)
            {
                Console.Error.WriteLine("Failed to start Python runtime.");
                return 3;
            }
            if (guiMode)
            {
                return 0;
            }
            proc.WaitForExit();
            return proc.ExitCode;
        }
    }
}
