package main

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"sort"
	"strings"

	"gopkg.in/yaml.v3"
)

const sdkVersion = "0.1.0"

type Manifest struct {
	ID          string   `yaml:"id"`
	Name        string   `yaml:"name"`
	Version     string   `yaml:"version"`
	API         string   `yaml:"api_version"`
	Description string   `yaml:"description,omitempty"`
	Author      string   `yaml:"author,omitempty"`
	Entry       string   `yaml:"entry"`
	Permissions []string `yaml:"permissions,omitempty"`
}

func main() {
	args := os.Args[1:]
	if len(args) > 0 && args[0] == "plugin" {
		args = args[1:]
	}
	if len(args) == 0 {
		usage()
		os.Exit(2)
	}
	var err error
	switch args[0] {
	case "version":
		fmt.Printf("Jarvis Plugin SDK %s\n", sdkVersion)
	case "init":
		err = initPlugin(args[1:])
	case "validate":
		err = validateCommand(args[1:])
	case "build":
		err = buildCommand(args[1:])
	case "run":
		err = runCommand(args[1:])
	case "help", "-h", "--help":
		usage()
	default:
		usage()
		err = fmt.Errorf("unknown command %q", args[0])
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}

func usage() {
	fmt.Print(`Jarvis Lua Plugin SDK

Usage:
  jarvis plugin init --name "My Plugin" --id "com.example.my-plugin" [directory]
  jarvis plugin validate [directory-or-archive]
  jarvis plugin build [-o dist/plugin.jarvis] [directory]
  jarvis plugin run [directory-or-archive] [--runner /path/to/jarvis-plugin-runner]

Commands:
  init       Create a Lua plugin project
  validate   Validate its manifest, entry point and package contents
  build      Create a .jarvis ZIP package
  run        Delegate execution to the Python Jarvis host runner
  version    Print SDK version

The run command requires a compatible Jarvis host runner. The SDK does not
embed or emulate Jarvis's Python/Lua runtime and J API.
`)
}

func initPlugin(args []string) error {
	fs := flag.NewFlagSet("init", flag.ContinueOnError)
	name := fs.String("name", "My Jarvis Plugin", "Human-readable plugin name")
	id := fs.String("id", "com.example.my-plugin", "Reverse-domain plugin identifier")
	version := fs.String("version", "1.0.0", "Plugin version")
	author := fs.String("author", "", "Plugin author")
	if err := fs.Parse(args); err != nil { return err }
	dir := "."
	if fs.NArg() > 0 { dir = fs.Arg(0) }
	if err := os.MkdirAll(filepath.Join(dir, "script"), 0755); err != nil { return err }
	if err := os.MkdirAll(filepath.Join(dir, "assets"), 0755); err != nil { return err }
	m := Manifest{ID:*id, Name:*name, Version:*version, API:"1", Entry:"script/entry.lua", Author:*author, Permissions:[]string{"commands", "events", "voice", "storage"}}
	data, err := yaml.Marshal(m); if err != nil { return err }
	if err = writeNew(filepath.Join(dir,"manifest.yaml"), data); err != nil { return err }
	entry := `-- Jarvis Lua plugin entry point.
-- The global J is provided by the Jarvis Python host at runtime.

J.events.on("startup", function()
    J.log.info("Plugin started")
end)

J.commands.register("hello", function(ctx)
    J.voice.say("Hello from Lua!")
end)
`
	if err = writeNew(filepath.Join(dir,"script","entry.lua"), []byte(entry)); err != nil { return err }
	readme := "# " + *name + "\n\nA Jarvis Lua plugin. Edit `manifest.yaml` and `script/entry.lua`.\n\nBuild with `jarvis plugin validate` and `jarvis plugin build`.\n"
	if err = writeNew(filepath.Join(dir,"README.md"), []byte(readme)); err != nil { return err }
	fmt.Printf("Created plugin project in %s\n", dir)
	return nil
}

func writeNew(path string, data []byte) error {
	if _, err := os.Stat(path); err == nil { return fmt.Errorf("%s already exists (refusing to overwrite)", path) }
	if err := os.MkdirAll(filepath.Dir(path),0755); err != nil { return err }
	return os.WriteFile(path,data,0644)
}

func loadManifest(dir string) (Manifest,error) {
	var m Manifest
	f,err := os.Open(filepath.Join(dir,"manifest.yaml")); if err != nil { return m,err }; defer f.Close()
	dec:=yaml.NewDecoder(f); dec.KnownFields(true)
	if err=dec.Decode(&m); err != nil { return m,fmt.Errorf("manifest.yaml: %w",err) }
	return m,nil
}

func validateManifest(m Manifest, dir string) error {
	var problems []string
	if !validID(m.ID) { problems=append(problems,"id must be reverse-domain style (for example com.example.weather)") }
	if strings.TrimSpace(m.Name)=="" { problems=append(problems,"name is required") }
	if !validVersion(m.Version) { problems=append(problems,"version must be semantic version (for example 1.2.3)") }
	if m.API!="1" { problems=append(problems,"api_version must be \"1\" (supported SDK contract)") }
	if m.Entry=="" || filepath.IsAbs(m.Entry) || path.Clean(m.Entry)!=m.Entry || strings.HasPrefix(m.Entry,"..") || strings.Contains(m.Entry,"\\") { problems=append(problems,"entry must be a safe relative path") }
	if len(problems)==0 {
		info,err:=os.Stat(filepath.Join(dir,filepath.FromSlash(m.Entry)))
		if err!=nil || info.IsDir() { problems=append(problems,"entry file does not exist: "+m.Entry) }
	}
	if len(problems)>0 { return errors.New(strings.Join(problems,"; ")) }
	return nil
}

func validID(s string) bool {
	if len(s)<3 || strings.ContainsAny(s," /\\:") { return false }
	parts:=strings.Split(s,".")
	if len(parts)<2 { return false }
	for _,p:=range parts { if p=="" { return false }; for _,r:=range p { if !(r>='a'&&r<='z'||r>='0'&&r<='9'||r=='-') { return false } } }
	return true
}
func validVersion(s string) bool {
	p:=strings.Split(s,"."); if len(p)!=3{return false}
	for _,v:=range p { if v=="" {return false}; for _,r:=range v {if r<'0'||r>'9'{return false}} }
	return true
}

func validateDir(dir string) (Manifest,error) {
	abs,err:=filepath.Abs(dir); if err!=nil{return Manifest{},err}
	m,err:=loadManifest(abs); if err!=nil{return m,err}
	if err=validateManifest(m,abs); err!=nil{return m,err}
	return m,walkPackage(abs)
}

func walkPackage(root string) error {
	return filepath.Walk(root,func(path string,info os.FileInfo,err error)error{
		if err!=nil{return err}
		rel,e:=filepath.Rel(root,path); if e!=nil{return e}
		if rel=="." {return nil}
		if info.Mode()&os.ModeSymlink!=0 {return fmt.Errorf("symlinks are not allowed: %s",rel)}
		if info.IsDir() {
			if info.Name()==".git" || info.Name()=="dist" {return filepath.SkipDir}
			return nil
		}
		if !info.Mode().IsRegular(){return fmt.Errorf("unsupported file type: %s",rel)}
		if strings.HasPrefix(rel,"..") || filepath.IsAbs(rel){return fmt.Errorf("unsafe path: %s",rel)}
		return nil
	})
}

func validateCommand(args []string) error {
	fs:=flag.NewFlagSet("validate",flag.ContinueOnError); _=fs.Parse(args)
	target:="."; if fs.NArg()>0 {target=fs.Arg(0)}
	if strings.EqualFold(filepath.Ext(target),".jarvis") {
		dir,err:=os.MkdirTemp("","jarvis-validate-*"); if err!=nil{return err}; defer os.RemoveAll(dir)
		if err=unpack(target,dir);err!=nil{return err}; target=dir
	}
	m,err:=validateDir(target); if err!=nil{return err}
	fmt.Printf("Valid plugin: %s (%s) v%s, API %s\n",m.Name,m.ID,m.Version,m.API)
	return nil
}

func buildCommand(args []string) error {
	fs:=flag.NewFlagSet("build",flag.ContinueOnError)
	out:=fs.String("o","","Output .jarvis path")
	if err:=fs.Parse(args);err!=nil{return err}
	dir:="."; if fs.NArg()>0{dir=fs.Arg(0)}
	m,err:=validateDir(dir); if err!=nil{return err}
	if *out=="" { *out=filepath.Join(dir,"dist",m.ID+".jarvis") }
	if filepath.Ext(*out)!=".jarvis" {return errors.New("output file must use .jarvis extension")}
	if err=os.MkdirAll(filepath.Dir(*out),0755);err!=nil{return err}
	if err=zipPackage(dir,*out);err!=nil{return err}
	f,err:=os.Open(*out);if err!=nil{return err}; h:=sha256.New();_,copyErr:=io.Copy(h,f);closeErr:=f.Close()
	if copyErr!=nil{return copyErr};if closeErr!=nil{return closeErr}
	fmt.Printf("Built %s\nSHA-256: %s\n",*out,hex.EncodeToString(h.Sum(nil)))
	return nil
}

func zipPackage(root,out string) error {
	root,err:=filepath.Abs(root);if err!=nil{return err}
	out,err=filepath.Abs(out);if err!=nil{return err}
	f,err:=os.Create(out);if err!=nil{return err}
	zw:=zip.NewWriter(f)
	var paths []string
	err=filepath.Walk(root,func(path string,info os.FileInfo,e error)error{
		if e!=nil{return e}; rel,e:=filepath.Rel(root,path);if e!=nil{return e}
		if rel=="."{return nil}
		if info.IsDir(){if info.Name()==".git"||info.Name()=="dist"{return filepath.SkipDir};return nil}
		if !info.Mode().IsRegular(){return fmt.Errorf("unsupported file: %s",rel)}
		if path==out{return nil}
		paths=append(paths,path);return nil
	})
	if err==nil {
		sort.Strings(paths)
		for _,path:=range paths{
			rel,_:=filepath.Rel(root,path); rel=filepath.ToSlash(rel)
			h,e:=zip.FileInfoHeader(mustStat(path));if e!=nil{err=e;break}
			h.Name=rel;h.Method=zip.Deflate
			w,e:=zw.CreateHeader(h);if e!=nil{err=e;break}
			src,e:=os.Open(path);if e!=nil{err=e;break}
			_,e=io.Copy(w,src);ce:=src.Close();if e==nil{e=ce};if e!=nil{err=e;break}
		}
	}
	ze:=zw.Close();fe:=f.Close()
	if err!=nil{return err};if ze!=nil{return ze};return fe
}
func mustStat(p string) os.FileInfo { i,_:=os.Stat(p); return i }

func unpack(archive,dest string) error {
	zr,err:=zip.OpenReader(archive);if err!=nil{return err};defer zr.Close()
	for _,f:=range zr.File{
		name:=filepath.Clean(filepath.FromSlash(f.Name))
		if filepath.IsAbs(name)||name==".."||strings.HasPrefix(name,".."+string(os.PathSeparator)){return fmt.Errorf("unsafe archive path: %s",f.Name)}
		target:=filepath.Join(dest,name)
		if !strings.HasPrefix(target,dest+string(os.PathSeparator))&&target!=dest{return fmt.Errorf("unsafe archive path: %s",f.Name)}
		if f.FileInfo().Mode()&os.ModeSymlink!=0{return fmt.Errorf("archive contains symlink: %s",f.Name)}
		if f.FileInfo().IsDir(){if err=os.MkdirAll(target,0755);err!=nil{return err};continue}
		if err=os.MkdirAll(filepath.Dir(target),0755);err!=nil{return err}
		in,e:=f.Open();if e!=nil{return e}
		out,e:=os.OpenFile(target,os.O_CREATE|os.O_EXCL|os.O_WRONLY,0644);if e!=nil{in.Close();return e}
		_,e=io.Copy(out,in);in.Close();ce:=out.Close();if e!=nil{return e};if ce!=nil{return ce}
	}
	return nil
}

func runCommand(args []string) error {
	fs:=flag.NewFlagSet("run",flag.ContinueOnError)
	runner:=fs.String("runner",os.Getenv("JARVIS_PLUGIN_RUNNER"),"Path to compatible Python Jarvis plugin host runner")
	if err:=fs.Parse(args);err!=nil{return err}
	target:=".";if fs.NArg()>0{target=fs.Arg(0)}
	if strings.EqualFold(filepath.Ext(target),".jarvis"){
		tmp,err:=os.MkdirTemp("","jarvis-plugin-run-*");if err!=nil{return err};defer os.RemoveAll(tmp)
		if err=unpack(target,tmp);err!=nil{return err};target=tmp
	}
	if _,err:=validateDir(target);err!=nil{return err}
	if *runner=="" {return errors.New("no Jarvis host runner configured; pass --runner or set JARVIS_PLUGIN_RUNNER (the SDK cannot emulate Python's J API)")}
	cmd:=exec.Command(*runner,"run",target);cmd.Stdin=os.Stdin;cmd.Stdout=os.Stdout;cmd.Stderr=os.Stderr
	return cmd.Run()
}
