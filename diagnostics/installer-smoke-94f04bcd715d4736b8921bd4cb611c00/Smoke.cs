using System;using System.IO;class Smoke{static void Main(){File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"booted.txt"),"ok");}}
