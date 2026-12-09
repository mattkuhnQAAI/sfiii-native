// Windows first-run UI. Preparation and game data remain local to the player's PC.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;

class Launcher : Form {
    static readonly string[] Profiles = {"scenario1-usa-v1_001", "scenario2-translation-v24", "scenario3-translation-v25_1"};
    int ProfileScenario(string identifier) {
        string folder=Path.Combine(root,"payload","app","profiles");
        if(!Directory.Exists(folder))return Array.IndexOf(Profiles,identifier)+1;
        int result=0;
        foreach(string file in Directory.GetFiles(folder,"*.json")) {
            var profile=Read(file);
            if((string)profile["id"]!=identifier)continue;
            if(result!=0)throw new Exception("Duplicate revision profile ID");
            result=Convert.ToInt32(profile["scenario"]);
        }
        return result;
    }
    // Stable stored keys retain older users' Scenario 2/3 folders.
    static readonly int[] Scenarios = {1,2,3,1};
    static readonly int[] DisplayGames = {0,3,1,2};
    static readonly string[] DataSuffixes = {"", "-Scenario2-v24", "-Scenario3-v25_1", "-Scenario1-Translated"};
    int ProfileGame(string identifier) {
        int scenario=ProfileScenario(identifier);
        return scenario<1 || scenario>3 ? -1 : scenario==1 && identifier!=Profiles[0] ? 3 : scenario-1;
    }
    void SelectGame(int key) {gameChoice.SelectedIndex=Array.IndexOf(DisplayGames,key);}
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    readonly TextBox cue = new TextBox(), work = new TextBox();
    readonly Button selectDisc = new Button(), selectWork = new Button(), prepare = new Button(), play = new Button(), cancel = new Button(), controller = new Button(), import = new Button(), openFolder = new Button(), graphics = new Button(), originalGraphics = new Button();
    readonly Button compatibility = new Button();
    readonly Label state = new Label();
    readonly ComboBox gameChoice = new ComboBox();
    readonly Panel surface = new Panel();
    readonly Button[] scenarioCards = {new Button(), new Button(), new Button(), new Button()};
    readonly Image[] covers = new Image[4];
    readonly PictureBox featuredCover = new PictureBox();
    readonly Label featuredScenario = new Label(), featuredTitle = new Label(), featuredCharacter = new Label(), artworkStatus = new Label();
    readonly Button scenarioOneEdition = new Button();
    static readonly string[] ScenarioTitles = {"God Warrior of the Kingdom", "Target: Child of God", "Bulzome Rising", "Premium Disc"};
    static readonly string[] Characters = {"Synbios", "Medion", "Julian", ""};
    static readonly Color Ink = Color.FromArgb(13,25,53), PanelBlue = Color.FromArgb(26,42,82),
        Gold = Color.FromArgb(223,190,121), Cream = Color.FromArgb(255,241,210),
        Muted = Color.FromArgb(194,207,231);
    int activeGame;
    string defaultDataRoot;
    readonly ProgressBar progress = new ProgressBar();
    Process worker, game;
    string settingsPath, fallbackSettingsPath, packageId;
    bool busy;
    bool cancelled;
    string lastError;
    string smokePlayRoot;

    static string Quote(string value) {
        StringBuilder b = new StringBuilder("\""); int slashes = 0;
        foreach(char ch in value) {
            if(ch == '\\') {++slashes; continue;}
            if(ch == '"') {b.Append('\\',slashes*2+1); b.Append('"');}
            else {b.Append('\\',slashes); b.Append(ch);}
            slashes=0;
        }
        b.Append('\\',slashes*2); return b.Append('"').ToString();
    }
    static string Hash(string path) {
        using(var f=File.OpenRead(path)) using(var h=SHA256.Create()) return BitConverter.ToString(h.ComputeHash(f)).Replace("-","").ToLowerInvariant();
    }
    Dictionary<string,object> Read(string path) {return json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));}
    Dictionary<string,object> ReadSavedSettings() {
        return Read(File.Exists(settingsPath) || String.IsNullOrEmpty(fallbackSettingsPath) ? settingsPath : fallbackSettingsPath);
    }
    void Ui(Action action) {if(!IsDisposed && IsHandleCreated) BeginInvoke(action);}
    Label TextAt(string text,int x,int y,int width,int height) {
        var label=new Label {Text=text,Left=x,Top=y,Width=width,Height=height,ForeColor=Cream,BackColor=Color.Transparent};
        surface.Controls.Add(label);return label;
    }
    void ButtonAt(Button button,string text,int x,int y,int width,EventHandler click) {
        button.Text=text;
        button.SetBounds(x,y,width,37);
        button.FlatStyle=FlatStyle.Flat;
        button.FlatAppearance.BorderColor=Gold;
        button.BackColor=PanelBlue;
        button.ForeColor=Cream;
        button.UseVisualStyleBackColor=false;
        button.Click+=click;
        surface.Controls.Add(button);
    }
    void PaintFrame(Graphics g,Rectangle rect,Color fill,bool selected) {
        using(var brush=new SolidBrush(fill))g.FillRectangle(brush,rect);
        using(var pen=new Pen(selected?Cream:Gold,selected?2:1))g.DrawRectangle(pen,rect);
        rect.Inflate(-4,-4);
        using(var pen=new Pen(Color.FromArgb(115,91,55)))g.DrawRectangle(pen,rect);
    }
    void DrawCoverPlaceholder(Graphics g,Rectangle rect,int index) {
        PaintFrame(g,rect,Color.FromArgb(16,28,55),false);
        using(var font=new Font("Georgia",Math.Min(rect.Width,rect.Height)/4f,FontStyle.Bold))
            TextRenderer.DrawText(g,new[]{"I","II","III","P"}[index],font,rect,Gold,
                TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
    }
    void DrawFairy(Graphics g,int x,int y) {
        // Original pixel cursor. Paint only the colored cells.
        string[] pixels={"........+.....","..ww..........","..wg..hh..ww..","...wg.heh.wgw.","....w.eh.wg...",
                         "...wgreeewg...","..wg..rrrww...","...w..rcr..w..",".....rrcr.....",
                         "....rrcrr.....",".....rrr......",".....e.e......","....h...h....."};
        string symbols="+wg herc".Replace(" ","");
        Color[] palette={Color.Gold,Color.Ivory,Color.MediumAquamarine,Color.Sienna,Color.PeachPuff,Color.SeaGreen,Gold};
        for(int row=0;row<pixels.Length;++row)for(int col=0;col<pixels[row].Length;++col) {
            int index=symbols.IndexOf(pixels[row][col]);
            if(index>=0)using(var brush=new SolidBrush(palette[index]))g.FillRectangle(brush,x+col*2,y+row*2,2,2);
        }
    }
    void PaintCard(Button button,int index,Graphics g) {
        bool selected=index==Scenarios[activeGame]-1;
        PaintFrame(g,new Rectangle(1,1,button.Width-3,button.Height-3),
            selected?Color.FromArgb(41,58,91):PanelBlue,selected);
        var coverBounds=new Rectangle(13,11,73,78);
        if(covers[index]!=null)g.DrawImage(covers[index],coverBounds);
        else DrawCoverPlaceholder(g,coverBounds,index);
        using(var heading=new Font("Segoe UI",9,FontStyle.Bold))
        using(var title=new Font("Georgia",12,FontStyle.Bold))
        using(var detail=new Font("Segoe UI",10)) {
            if(index==3) {
                // Use grayscale antialiasing for the disabled card's painted text.
                // This avoids colored edges from ClearType over the dark panel.
                var previousHint=g.TextRenderingHint;
                g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
                using(var labelBrush=new SolidBrush(Gold))
                using(var titleBrush=new SolidBrush(Cream))
                using(var detailBrush=new SolidBrush(Muted)) {
                    g.DrawString("BONUS DISC",heading,labelBrush,97,11);
                    g.DrawString(ScenarioTitles[index],title,titleBrush,97,34);
                    g.DrawString("Reserved for future support",detail,detailBrush,97,77);
                }
                g.TextRenderingHint=previousHint;
            } else {
                TextRenderer.DrawText(g,"SCENARIO "+(index+1),heading,new Point(98,11),Gold);
                TextRenderer.DrawText(g,ScenarioTitles[index],title,new Rectangle(98,32,208,42),
                    Cream,TextFormatFlags.WordBreak|TextFormatFlags.NoPadding);
                TextRenderer.DrawText(g,Characters[index],detail,new Point(96,76),Muted);
            }
        }
        if(selected)DrawFairy(g,292,52);
        if(button.Focused)ControlPaint.DrawFocusRectangle(g,new Rectangle(7,7,button.Width-14,button.Height-14),Cream,PanelBlue);
    }
    void RefreshArtwork() {
        int index=Scenarios[activeGame]-1;
        featuredCover.Image=covers[index];featuredCover.Invalidate();
        featuredScenario.Text="SCENARIO "+(index+1)+(index==0?(activeGame==3?"   /   TRANSLATED":"   /   ORIGINAL USA"):"");
        featuredTitle.Text=ScenarioTitles[index];
        featuredCharacter.Text=Characters[index];
        scenarioOneEdition.Visible=index==0;
        scenarioOneEdition.Text=activeGame==3?"Use original USA":"Use translated edition";
        artworkStatus.Text=File.Exists(Path.Combine(work.Text,"ai-packs.json"))?"Packs attached":"Original artwork";
        foreach(var card in scenarioCards)card.Invalidate();
    }
    public Launcher(string testRoot) {
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Text="Shining Force III Native";
        Font=new Font("Segoe UI",10);
        ForeColor=Cream;BackColor=Ink;
        StartPosition=FormStartPosition.CenterScreen;
        AutoScroll=true;
        var available=Screen.PrimaryScreen.WorkingArea.Size;
        ClientSize=new Size(Math.Min(1180,available.Width-32),Math.Min(748,available.Height-56));
        MinimumSize=new Size(680,550);
        surface.Size=new Size(1176,742);surface.BackColor=Ink;
        Controls.Add(surface);
        surface.Paint+=delegate(object sender,PaintEventArgs e) {
            PaintFrame(e.Graphics,new Rectangle(12,10,1150,63),PanelBlue,false);
            PaintFrame(e.Graphics,new Rectangle(379,87,783,204),PanelBlue,false);
            foreach(int y in new[]{305,378,451})
                PaintFrame(e.Graphics,new Rectangle(379,y,783,64),PanelBlue,false);
            using(var pen=new Pen(Gold))e.Graphics.DrawLine(pen,19,641,1161,641);
        };
        var heading=TextAt("Shining Force III Native",20,18,1135,48);
        heading.TextAlign=ContentAlignment.MiddleCenter;heading.Font=new Font("Georgia",27,FontStyle.Bold);

        gameChoice.DropDownStyle=ComboBoxStyle.DropDownList;
        gameChoice.Items.AddRange(new object[]{"Scenario 1 â€” original USA","Scenario 1 â€” translated (experimental)","Scenario 2","Scenario 3"});
        gameChoice.SelectedIndex=0;
        gameChoice.Visible=false;gameChoice.TabStop=false;
        surface.Controls.Add(gameChoice);
        for(int item=0;item<scenarioCards.Length;++item) {
            int index=item;
            string art=Path.Combine(root,"artwork","scenario-"+(index+1)+".png");
            try {using(var image=Image.FromFile(art))covers[index]=new Bitmap(image);} catch(IOException){} catch(ArgumentException){}
            var card=scenarioCards[index];
            card.SetBounds(20,88+index*131,339,112);
            card.FlatStyle=FlatStyle.Flat;card.FlatAppearance.BorderSize=0;
            card.AccessibleName=index==3?"Premium Disc, reserved":"Scenario "+(index+1)+", "+ScenarioTitles[index];
            card.Enabled=index!=3;card.TabStop=index!=3;
            card.Paint+=delegate(object sender,PaintEventArgs e){PaintCard(card,index,e.Graphics);};
            if(index!=3)card.Click+=delegate {SelectGame(index==0 && activeGame==3?3:index);};
            surface.Controls.Add(card);
        }

        featuredCover.SetBounds(400,102,164,172);featuredCover.SizeMode=PictureBoxSizeMode.Zoom;
        featuredCover.Paint+=delegate(object sender,PaintEventArgs e) {
            if(featuredCover.Image==null)DrawCoverPlaceholder(e.Graphics,new Rectangle(1,1,featuredCover.Width-3,featuredCover.Height-3),Scenarios[activeGame]-1);
        };
        surface.Controls.Add(featuredCover);
        featuredScenario.SetBounds(586,109,551,23);featuredScenario.ForeColor=Gold;
        featuredTitle.SetBounds(586,140,550,70);featuredTitle.Font=new Font("Georgia",23,FontStyle.Bold);
        featuredCharacter.SetBounds(587,207,550,25);featuredCharacter.ForeColor=Muted;
        foreach(var label in new[]{featuredScenario,featuredTitle,featuredCharacter}) {
            label.BackColor=Color.Transparent;surface.Controls.Add(label);
        }
        ButtonAt(scenarioOneEdition,"Use translated edition",587,242,206,delegate {SelectGame(activeGame==3?0:3);});

        foreach(var entry in new[]{cue,work}) {
            entry.BackColor=Ink;entry.ForeColor=Cream;entry.BorderStyle=BorderStyle.FixedSingle;
            surface.Controls.Add(entry);
        }
        TextAt("Disc image Â· CUE or CHD",394,312,520,20);
        cue.SetBounds(394,337,606,25);
        ButtonAt(selectDisc,"Browseâ€¦",1010,321,135,delegate {
            using(var d=new OpenFileDialog {Filter="Saturn disc image (*.cue;*.chd)|*.cue;*.chd",Title="Choose your own supported Saturn disc"})
                if(d.ShowDialog(this)==DialogResult.OK)cue.Text=d.FileName;
        });
        TextAt("Game and saves",394,386,450,20);
        work.SetBounds(394,410,485,24);
        ButtonAt(selectWork,"Chooseâ€¦",889,394,116,delegate {
            using(var d=new FolderBrowserDialog {Description="Choose the folder for this game's saves, quick states, and prepared files.",SelectedPath=work.Text})
                if(d.ShowDialog(this)==DialogResult.OK)work.Text=d.SelectedPath;
        });
        ButtonAt(openFolder,"Open folder",1015,394,130,delegate {
            if(Directory.Exists(work.Text))Process.Start("explorer.exe",Quote(work.Text));
            else MessageBox.Show(this,"This folder will be created when you prepare the game.","Save folder");
        });

        TextAt("Optional graphics",394,459,400,20);
        artworkStatus.SetBounds(395,482,435,21);artworkStatus.ForeColor=Muted;artworkStatus.BackColor=Color.Transparent;
        surface.Controls.Add(artworkStatus);
        ButtonAt(graphics,"Manage packsâ€¦",843,467,145,delegate {SelectGraphics();});
        ButtonAt(originalGraphics,"Use original artwork",998,467,147,delegate {RunGraphicsTool(null);});

        ButtonAt(play,"Play",382,531,379,delegate {Play(null,EventArgs.Empty);});
        play.Height=53;play.Font=new Font("Georgia",19,FontStyle.Bold);play.BackColor=Color.FromArgb(143,104,48);
        ButtonAt(prepare,"Prepare game",775,531,385,Prepare);
        prepare.Height=53;prepare.Font=new Font("Georgia",16,FontStyle.Bold);
        state.SetBounds(382,595,650,25);state.ForeColor=Muted;surface.Controls.Add(state);
        progress.SetBounds(383,621,774,10);surface.Controls.Add(progress);
        ButtonAt(cancel,"Cancel",1049,586,111,delegate {CancelWorker();});

        ButtonAt(controller,"Controller setup",20,657,365,delegate {LaunchControllerSetup();});
        ButtonAt(import,"Save manager",402,657,365,delegate {LaunchScript("import-saturn-save.ps1",true);});
        ButtonAt(compatibility,"Test disc compatibility",784,657,376,delegate {StartPreparation(true);});
        TextAt("Each edition keeps its own disc and game folder.",20,709,1140,22).ForeColor=Muted;
        fallbackSettingsPath=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SFIII Native","launcher.json");
        settingsPath=Path.Combine(root,"launcher-settings.json");
        work.Text=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SFIII Native","Game");
        if(testRoot!=null) {settingsPath=Path.Combine(testRoot,"launcher.json");fallbackSettingsPath=null;work.Text=Path.Combine(testRoot,"Game");}
        defaultDataRoot=work.Text;
        try {var s=ReadSavedSettings();cue.Text=(string)s["cue"];work.Text=(string)s["work"];
            if(s.ContainsKey("selected")) {activeGame=Math.Max(0,Math.Min(Scenarios.Length-1,Convert.ToInt32(s["selected"])));SelectGame(activeGame);}
        } catch { }
        gameChoice.SelectedIndexChanged+=delegate {
            if(busy)return;SaveSettings();activeGame=DisplayGames[gameChoice.SelectedIndex];busy=true;
            cue.Text="";work.Text=defaultDataRoot+DataSuffixes[activeGame];
            try {var s=ReadSavedSettings();var games=(Dictionary<string,object>)s["games"];
                var entry=(Dictionary<string,object>)games[activeGame.ToString()];cue.Text=(string)entry["cue"];work.Text=(string)entry["work"];
            } catch { }
            busy=false;SaveSettings();RefreshReady();
        };
        try {packageId=(string)Read(Path.Combine(root,"payload","package.json"))["build_id"];} catch {state.Text="Extract the complete application ZIP before running it.";prepare.Enabled=false;}
        cue.TextChanged+=delegate {if(!busy)RefreshReady();};
        work.TextChanged+=delegate {if(!busy)RefreshReady();};
        Shown+=delegate {RefreshReady();};
        FormClosing+=delegate(object sender,FormClosingEventArgs e) {
            if(busy && MessageBox.Show(this,"Cancel preparation and close? Existing saves will be kept.","Preparation is running",MessageBoxButtons.YesNo)!=DialogResult.Yes) {e.Cancel=true;return;}
            CancelWorker();
        };
    }
    void SaveSettings() {
        Directory.CreateDirectory(Path.GetDirectoryName(settingsPath));
        Dictionary<string,object> games=new Dictionary<string,object>();
        try {games=(Dictionary<string,object>)ReadSavedSettings()["games"];} catch { }
        games[activeGame.ToString()]=new Dictionary<string,object>{{"cue",cue.Text},{"work",work.Text}};
        string text=json.Serialize(new Dictionary<string,object>{{"cue",cue.Text},{"work",work.Text},{"selected",activeGame},{"games",games}});
        try {File.WriteAllText(settingsPath,text);} catch(Exception error) {
            if(String.IsNullOrEmpty(fallbackSettingsPath) || !(error is IOException || error is UnauthorizedAccessException))throw;
            Directory.CreateDirectory(Path.GetDirectoryName(fallbackSettingsPath));File.WriteAllText(fallbackSettingsPath,text);
        }
    }
    bool Ready() {
        try {
            var prepared=Read(Path.Combine(work.Text,"desktop-ready.json"));
            string preparedCue=(string)prepared["cue"];
            string source=prepared.ContainsKey("source") ? (string)prepared["source"] : preparedCue;
            if(!prepared.ContainsKey("profile_id") && activeGame!=0)return false;
            if(prepared.ContainsKey("profile_id") && ProfileGame((string)prepared["profile_id"])!=activeGame)return false;
            if(String.IsNullOrWhiteSpace(cue.Text))cue.Text=source;
            if(!String.Equals(Path.GetFullPath(cue.Text),Path.GetFullPath(source),StringComparison.OrdinalIgnoreCase))return false;
            string selected=File.ReadAllText(Path.Combine(work.Text,"native-build.txt")).Trim();
            string expected=prepared.ContainsKey("build_directory") ? (string)prepared["build_directory"] : "build-desktop-"+packageId;
            if(!System.Text.RegularExpressions.Regex.IsMatch(expected,@"^build-desktop-[A-Za-z0-9_-]+$") || selected!=expected || (string)prepared["build_id"]!=packageId)return false;
            string exe=Path.Combine(work.Text,selected,"saturn.exe");
            return File.Exists(source) && File.Exists(preparedCue) && Hash(exe)==(string)prepared["executable_sha256"];
        } catch {return false;}
    }
    void RefreshReady() {
        if(busy)return;
        RefreshArtwork();
        bool ready=Ready(),playing=game!=null;
        play.Enabled=ready && !playing;controller.Enabled=ready && !playing;import.Enabled=ready && !playing;
        graphics.Enabled=ready && !playing;originalGraphics.Enabled=ready && !playing && File.Exists(Path.Combine(work.Text,"ai-packs.json"));
        gameChoice.Enabled=!playing;prepare.Enabled=packageId!=null && !playing;selectDisc.Enabled=selectWork.Enabled=cue.Enabled=work.Enabled=!playing;
        compatibility.Enabled=prepare.Enabled;
        scenarioOneEdition.Enabled=!playing;
        for(int index=0;index<3;++index)scenarioCards[index].Enabled=!playing;
        cancel.Enabled=false;
        state.Text=packageId==null ? "Extract the complete application ZIP before running it." : playing ? "Game running. Close the game to change setup or import saves." : ready ? "Ready to play." : "Select your CUE or CHD image and click Prepare game.";
    }
    void SetBusy(bool value) {
        busy=value;gameChoice.Enabled=!value;prepare.Enabled=play.Enabled=controller.Enabled=import.Enabled=graphics.Enabled=originalGraphics.Enabled=selectDisc.Enabled=selectWork.Enabled=cue.Enabled=work.Enabled=!value;
        compatibility.Enabled=!value;
        scenarioOneEdition.Enabled=!value;
        for(int index=0;index<3;++index)scenarioCards[index].Enabled=!value;
        cancel.Enabled=value;progress.Style=value ? ProgressBarStyle.Marquee : ProgressBarStyle.Continuous;progress.Value=0;
        if(!value)RefreshReady();
    }
    void Prepare(object sender,EventArgs e) {
        StartPreparation(false);
    }
    void StartPreparation(bool testOnly) {
        if(!File.Exists(cue.Text)) {MessageBox.Show(this,"Choose your supported CUE or CHD image first.");return;}
        try {
            work.Text=Path.GetFullPath(work.Text);cue.Text=Path.GetFullPath(cue.Text);SaveSettings();
            cancelled=false;lastError=null;
            string python=Path.Combine(root,"payload","python","python.exe"),script=Path.Combine(root,"payload","app","desktop","prepare.py");
            string destination=testOnly ? Path.Combine(work.Text,"compatibility-tests",Guid.NewGuid().ToString("N").Substring(0,12)) : work.Text;
            string arguments="-X utf8 -B "+Quote(script)+" --cue "+Quote(cue.Text)+" --work "+Quote(destination)+" --scenario "+Scenarios[activeGame];
            if(testOnly) {
                arguments+=" --compatibility-test";
                string dat=Path.Combine(work.Text,"redump-saturn.dat");
                if(File.Exists(dat))arguments+=" --redump-dat "+Quote(dat);
            }
            worker=new Process {StartInfo=new ProcessStartInfo(python,arguments) {UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true},EnableRaisingEvents=true};
            worker.OutputDataReceived+=delegate(object s,DataReceivedEventArgs output) {
                if(output.Data==null || !output.Data.StartsWith("SF3_STATUS "))return;
                try {var data=json.Deserialize<Dictionary<string,object>>(output.Data.Substring(11));Ui(delegate {
                    state.Text=(string)data["message"];if((string)data["phase"]=="error")lastError=state.Text;
                    int total=Convert.ToInt32(data["total"]),done=Convert.ToInt32(data["done"]);
                    if(total>0) {progress.Style=ProgressBarStyle.Continuous;progress.Maximum=total;progress.Value=Math.Min(total,done);}
                });} catch { }
            };
            worker.ErrorDataReceived+=delegate(object s,DataReceivedEventArgs output) {if(output.Data!=null)Ui(delegate {state.Text="Preparation stopped. See the setup log in your game-data folder.";});};
            worker.Exited+=delegate {worker.WaitForExit();int code=worker.ExitCode;Ui(delegate {
                SetBusy(false);if(cancelled)state.Text="Preparation cancelled. Your saves were kept; you can retry.";
                else if(code!=0) {state.Text="Preparation did not finish. Your saves were kept.";MessageBox.Show(this,lastError ?? "Preparation did not finish. Check available disk space and the setup log under preparation in your game-data folder.","Preparation stopped");}
                else if(testOnly) {state.Text="Isolated boot test passed. Gameplay validation is still pending.";MessageBox.Show(this,"The report is saved in "+destination,"Disc compatibility");}
            });};
            SetBusy(true);state.Text="Starting preparation...";worker.Start();worker.BeginOutputReadLine();worker.BeginErrorReadLine();
        } catch(Exception error) {SetBusy(false);MessageBox.Show(this,error.Message,"Could not start preparation");}
    }
    void CancelWorker() {
        if(worker==null)return;
        try {if(!worker.HasExited) {
            cancelled=true;
            var start=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),"/PID "+worker.Id+" /T /F") {UseShellExecute=false,CreateNoWindow=true};
            using(var killer=Process.Start(start)) killer.WaitForExit();
        }} catch { }
    }
    void Play(object sender,EventArgs e) {
        try {
            if(!Ready()) {RefreshReady();return;}
            SaveSettings();File.WriteAllText(Path.Combine(work.Text,"save-import-python.txt"),Path.Combine(root,"payload","python","python.exe"));
            var start=ScriptStart("run-native.ps1",false);
            if(smokePlayRoot!=null)start.Arguments+=" -Headless -VBlanks 1800";
            start.RedirectStandardOutput=true;start.RedirectStandardError=true;
            var launchLog=new StreamWriter(Path.Combine(work.Text,"desktop-launch.log"),false,Encoding.UTF8) {AutoFlush=true};
            launchLog.WriteLine(start.FileName+" "+start.Arguments);
            game=new Process {StartInfo=start,EnableRaisingEvents=true};
            game.OutputDataReceived+=delegate(object s,DataReceivedEventArgs output) {if(output.Data!=null)lock(launchLog)launchLog.WriteLine(output.Data);};
            game.ErrorDataReceived+=delegate(object s,DataReceivedEventArgs output) {if(output.Data!=null)lock(launchLog)launchLog.WriteLine(output.Data);};
            game.Exited+=delegate {game.WaitForExit();int code=game.ExitCode;launchLog.Dispose();Ui(delegate {
                game.Dispose();game=null;RefreshReady();
                if(code!=0)state.Text="Game stopped with an error. See desktop-launch.log in your data folder.";
                if(smokePlayRoot!=null) {File.WriteAllText(Path.Combine(smokePlayRoot,code==0 ? "play-passed.txt" : "play-failed.txt"),"Play launcher exit: "+code);Environment.ExitCode=code;Close();}
            });};game.Start();game.BeginOutputReadLine();game.BeginErrorReadLine();RefreshReady();
        } catch(Exception error) {game=null;RefreshReady();MessageBox.Show(this,error.Message,"Could not launch game");}
    }
    ProcessStartInfo ScriptStart(string name,bool sta) {
        string powershell=Path.Combine(Environment.SystemDirectory,"WindowsPowerShell","v1.0","powershell.exe");
        var start=new ProcessStartInfo(powershell,"-NoProfile -ExecutionPolicy Bypass "+(sta ? "-STA " : "")+"-File "+Quote(Path.Combine(work.Text,name))+" -Work "+Quote(work.Text)) {UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=work.Text};
        start.EnvironmentVariables["PSModulePath"]=Path.Combine(Environment.SystemDirectory,"WindowsPowerShell","v1.0","Modules");
        return start;
    }
    void LaunchScript(string name,bool sta) {try {Process.Start(ScriptStart(name,sta));} catch(Exception e) {MessageBox.Show(this,e.Message);}}
    ProcessStartInfo ControllerSetupStart() {
        // Setup asks for console input. The wrapper also keeps detection/error
        // messages visible when setup exits before a controller is selected.
        return new ProcessStartInfo(Path.Combine(work.Text,"Controller Setup.cmd")) {UseShellExecute=true,WorkingDirectory=work.Text,WindowStyle=ProcessWindowStyle.Normal};
    }
    void LaunchControllerSetup() {try {Process.Start(ControllerSetupStart());} catch(Exception e) {MessageBox.Show(this,e.Message,"Could not open controller setup");}}
    void SelectGraphics() {
        using(var d=new OpenFileDialog {Filter="Graphics builder report (packs-report.json)|packs-report.json|JSON files (*.json)|*.json",Title="Choose packs-report.json from the optional graphics builder"})
            if(d.ShowDialog(this)==DialogResult.OK)RunGraphicsTool(d.FileName);
    }
    void RunGraphicsTool(string report) {
        if(busy || game!=null || !Ready())return;
        try {
            string python=Path.Combine(root,"payload","python","python.exe");
            string script=Path.Combine(root,"payload","app","desktop","ai_packs.py");
            string args="-X utf8 -B "+Quote(script)+(report==null ? " detach" : " attach --report "+Quote(report)+" --profiles "+Quote(Path.Combine(root,"payload","app","profiles")))+" --game-dir "+Quote(work.Text);
            var start=new ProcessStartInfo(python,args) {UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true};
            using(var process=Process.Start(start)) {
                string output=process.StandardOutput.ReadToEnd(),error=process.StandardError.ReadToEnd();process.WaitForExit();
                if(process.ExitCode!=0)throw new InvalidOperationException(String.IsNullOrWhiteSpace(error)?output:error);
            }
            RefreshReady();state.Text=report==null ? "Original artwork selected. Saves are unchanged." : "Optional artwork attached. Choose AI graphics in the game's menu.";
        } catch(Exception error) {MessageBox.Show(this,error.Message,"Optional graphics");}
    }
    [STAThread] static void Main(string[] args) {
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        string testRoot=args.Length==2 && (args[0]=="--self-test" || args[0]=="--self-test-ready") ? Path.GetFullPath(args[1]) : null;
        var form=new Launcher(testRoot);
        if(testRoot!=null && args[0]=="--self-test-ready") {
            try {
                var ready=form.Read(Path.Combine(testRoot,"desktop-ready.json"));
                if(ready.ContainsKey("profile_id")) {
                    int index=form.ProfileGame((string)ready["profile_id"]);
                    if(index>=0) {form.busy=true;form.activeGame=index;form.SelectGame(index);form.busy=false;}
                }
            } catch { }
            form.work.Text=testRoot;form.smokePlayRoot=testRoot;
            form.Shown+=delegate {
                int wanted=form.activeGame;
                for(int key=0;key<Scenarios.Length;++key) {
                    form.activeGame=key;
                    if(form.Ready()!=(key==wanted)) {File.WriteAllText(Path.Combine(testRoot,"play-failed.txt"),"Prepared revision accepted by wrong game entry");Environment.ExitCode=1;form.Close();return;}
                }
                form.activeGame=wanted;
                form.RefreshReady();
                if(!form.Ready() || !form.play.Enabled || !form.controller.Enabled || !form.import.Enabled || !form.graphics.Enabled || form.originalGraphics.Enabled!=File.Exists(Path.Combine(testRoot,"ai-packs.json"))) {File.WriteAllText(Path.Combine(testRoot,"play-failed.txt"),"Prepared controls are not ready");Environment.ExitCode=1;form.Close();return;}
                if(form.gameChoice.SelectedIndex!=Array.IndexOf(DisplayGames,form.activeGame) || !form.gameChoice.Text.Contains("Scenario "+Scenarios[form.activeGame])) {File.WriteAllText(Path.Combine(testRoot,"play-failed.txt"),"Prepared game selection is incorrect");Environment.ExitCode=1;form.Close();return;}
                form.Refresh();form.gameChoice.Refresh();Application.DoEvents();
                using(var image=new Bitmap(form.Width,form.Height)) {form.DrawToBitmap(image,new Rectangle(Point.Empty,form.Size));image.Save(Path.Combine(testRoot,"ready-launcher.png"));}
                form.Play(null,EventArgs.Empty);
            };
            Application.Run(form);return;
        }
        if(testRoot!=null) form.Shown+=delegate {
            try {
                Directory.CreateDirectory(testRoot);form.SetBusy(true);
                if(form.prepare.Enabled || form.play.Enabled || form.graphics.Enabled || form.originalGraphics.Enabled || !form.cancel.Enabled)throw new Exception("Busy controls are invalid");
                form.SetBusy(false);if(form.play.Enabled || form.graphics.Enabled || form.originalGraphics.Enabled)throw new Exception("Unprepared installation must not be playable or accept artwork");
                var controllerStart=form.ControllerSetupStart();
                if(!controllerStart.UseShellExecute || controllerStart.CreateNoWindow || controllerStart.WindowStyle!=ProcessWindowStyle.Normal || controllerStart.FileName!=Path.Combine(form.work.Text,"Controller Setup.cmd") || controllerStart.WorkingDirectory!=form.work.Text)
                    throw new Exception("Controller setup must open the persistent interactive console in this game's folder");
                string firstWork=form.work.Text;form.cue.Text=Path.Combine(testRoot,"first.cue");
                form.SelectGame(1);
                if(form.work.Text==firstWork || form.cue.Text!="")throw new Exception("Game selection must isolate progress");
                form.cue.Text=Path.Combine(testRoot,"second.chd");form.SelectGame(0);
                if(form.work.Text!=firstWork || form.cue.Text!=Path.Combine(testRoot,"first.cue") || form.gameChoice.SelectedIndex!=0 || !form.gameChoice.Text.Contains("Scenario 1"))throw new Exception("Game selection did not remember per-game paths");
                form.SelectGame(2);string thirdWork=form.work.Text;
                if(thirdWork==firstWork || !thirdWork.EndsWith("-Scenario3-v25_1") || form.cue.Text!="")throw new Exception("Scenario 3 needs a separate data folder");
                form.cue.Text=Path.Combine(testRoot,"third.cue");form.SelectGame(1);
                if(form.cue.Text!=Path.Combine(testRoot,"second.chd") || form.work.Text==thirdWork)throw new Exception("Scenario 3 selection overwrote Scenario 2");
                form.SelectGame(2);
                if(form.work.Text!=thirdWork || form.cue.Text!=Path.Combine(testRoot,"third.cue"))throw new Exception("Scenario 3 paths were not restored");
                form.SelectGame(3);string translatedWork=form.work.Text;
                if(translatedWork==firstWork || translatedWork==thirdWork || Scenarios[form.activeGame]!=1)throw new Exception("Translated Scenario 1 must have separate progress and prepare as Scenario 1");
                form.cue.Text=Path.Combine(testRoot,"translated.cue");form.SelectGame(0);
                if(form.work.Text!=firstWork || form.cue.Text!=Path.Combine(testRoot,"first.cue"))throw new Exception("Translated Scenario 1 changed original USA settings");
                form.SelectGame(3);
                if(form.work.Text!=translatedWork || form.cue.Text!=Path.Combine(testRoot,"translated.cue"))throw new Exception("Translated Scenario 1 paths were not restored");
                form.SelectGame(0);
                using(var image=new Bitmap(form.Width,form.Height)) {form.DrawToBitmap(image,new Rectangle(Point.Empty,form.Size));image.Save(Path.Combine(testRoot,"launcher.png"));}
                form.SaveSettings();
                string legacy=Path.Combine(testRoot,"legacy-settings.json"),original=File.ReadAllText(form.settingsPath);
                File.WriteAllText(legacy,original);form.fallbackSettingsPath=legacy;form.settingsPath=Path.Combine(testRoot,"portable-settings.json");
                if((string)form.ReadSavedSettings()["work"]!=firstWork)throw new Exception("Legacy settings migration failed");
                form.work.Text=Path.Combine(testRoot,"remembered-game");form.SaveSettings();
                if(!File.Exists(form.settingsPath) || (string)form.ReadSavedSettings()["work"]!=form.work.Text || File.ReadAllText(legacy)!=original)
                    throw new Exception("Portable settings must retain game paths without rewriting the legacy settings");
                File.WriteAllText(Path.Combine(testRoot,"passed.txt"),"PASS: first-run state, busy/cancel controls, per-game paths, portable settings migration and UI rendering");
            } catch(Exception error) {File.WriteAllText(Path.Combine(testRoot,"failed.txt"),error.ToString());Environment.ExitCode=1;}
            form.Close();
        };
        Application.Run(form);
    }
}
