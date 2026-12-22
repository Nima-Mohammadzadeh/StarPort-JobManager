/* template_picture.exe: BarTender makes a PNG of each template, the way the team's Template Picture Exporter does it.
   Usage: template_picture.exe <list file>. Each line of the list (UTF-8): template <tab> picture <tab> 1 to replace a picture.
   Prints one line per template: OK or FAIL <tab> message. Database use is off, nothing is printed and no template is saved.
   template_pictures.py compiles this on the host PC with the C# compiler that comes with Windows (C# 5 only). */
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;

static class TemplatePicture
{
    const int NoSave = 1, Color24 = 4, Dpi = 300;

    static void Release(object o)
    {
        if (o != null && Marshal.IsComObject(o)) try { Marshal.ReleaseComObject(o); } catch (Exception) { }
    }

    /* A blank picture means the template did not draw: better no picture than an empty one. */
    static void Check(string path)
    {
        if (!File.Exists(path)) throw new IOException("BarTender did not make a picture.");
        using (Image im = Image.FromFile(path, true))
        {
            double scale = Math.Min(1.0, 256.0 / Math.Max(im.Width, im.Height));
            int w = Math.Max(1, (int)Math.Round(im.Width * scale)), h = Math.Max(1, (int)Math.Round(im.Height * scale));
            using (Bitmap small = new Bitmap(w, h))
            {
                using (Graphics g = Graphics.FromImage(small))
                {
                    g.Clear(Color.White);
                    g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                    g.DrawImage(im, new Rectangle(0, 0, w, h));
                }
                int first = small.GetPixel(0, 0).ToArgb();
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                        if (small.GetPixel(x, y).ToArgb() != first) return;
            }
        }
        throw new IOException("The picture is blank.");
    }

    static void Export(object formats, string source, string target, bool replace)
    {
        if (File.Exists(target) && !replace) throw new IOException("There is already a picture. It was kept.");
        FileInfo before = new FileInfo(source);
        long size = before.Length;
        DateTime modified = before.LastWriteTimeUtc;
        string folder = Path.GetDirectoryName(target), temp = Path.Combine(folder, ".bt-export-" + Guid.NewGuid().ToString("N") + ".png");
        object document = null;
        try
        {
            document = ((dynamic)formats).Open(source, false, "");
            if (document == null) throw new InvalidOperationException("BarTender could not open the template.");
            dynamic doc = document;
            doc.UseDatabase = false;
            if (Convert.ToBoolean(doc.UseDatabase)) throw new InvalidOperationException("The template's database could not be turned off.");
            Directory.CreateDirectory(folder);
            doc.ExportToFile(temp, "PNG", Color24, Dpi, NoSave);
            Check(temp);
            doc.Close(NoSave);
            Release(document);
            document = null;
            FileInfo after = new FileInfo(source);
            if (after.Length != size || after.LastWriteTimeUtc != modified) throw new IOException("The template changed while its picture was being made. Try again.");
            if (File.Exists(target) && replace) File.Replace(temp, target, null); else File.Move(temp, target);
        }
        finally
        {
            if (document != null) { try { ((dynamic)document).Close(NoSave); } catch (Exception) { } Release(document); }
            if (File.Exists(temp)) try { File.Delete(temp); } catch (Exception) { }
        }
    }

    static HashSet<int> Running() { return new HashSet<int>(Process.GetProcessesByName("bartend").Select(p => p.Id)); }

    static void Say(string line) { Console.WriteLine(line.Replace("\r", " ").Replace("\n", " ")); Console.Out.Flush(); }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        object app = null, formats = null;
        try
        {
            string[] lines = File.ReadAllLines(args[0], Encoding.UTF8);
            HashSet<int> before = Running();
            try
            {
                app = Activator.CreateInstance(Type.GetTypeFromProgID("BarTender.Application", true));
                foreach (int id in Running().Where(i => !before.Contains(i))) Say("PID\t" + id);      // ours, so a hung one can be stopped
                ((dynamic)app).Visible = false;
                formats = ((dynamic)app).Formats;
            }
            catch (Exception e) { Say("STOP\tBarTender could not be started on this PC: " + e.Message); return 2; }
            foreach (string line in lines.Where(l => l.Length > 0))
            {
                string[] f = line.Split('\t');
                try { Export(formats, f[0], f[1], f[2] == "1"); Say("OK\t"); }
                catch (Exception e) { Say("FAIL\t" + e.Message); }
            }
            return 0;
        }
        finally
        {
            Release(formats);
            if (app != null) { try { ((dynamic)app).Quit(NoSave); } catch (Exception) { } Release(app); }
        }
    }
}
