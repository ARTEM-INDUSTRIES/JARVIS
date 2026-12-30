package main

import (
 "flag"
 "fmt"
 "os"
 "path/filepath"

 "github.com/artem-industries/jarvis/internal/plugin"
)

func runPlugin(args []string) {
 if len(args)==0 { pluginUsage(); os.Exit(2) }
 switch args[0] {
 case "init": pluginInit(args[1:])
 case "build": pluginBuild(args[1:])
 case "run": pluginRun(args[1:])
 default: fmt.Fprintf(os.Stderr,"jarvis plugin: unknown command %q\n",args[0]);pluginUsage();os.Exit(2)
 }
}
func pluginUsage(){
 fmt.Fprintln(os.Stderr,"Usage: jarvis plugin <init|build|run> [options]")
 fmt.Fprintln(os.Stderr,"  init <directory>   create a Lua module project")
 fmt.Fprintln(os.Stderr,"  build [directory]  validate and package a module as .jarvis")
 fmt.Fprintln(os.Stderr,"  run [directory]    validate module; runtime bridge is not yet available")
}
func pluginInit(args []string){
 fs:=flag.NewFlagSet("plugin init",flag.ExitOnError)
 name:=fs.String("name","","module display name");kind:=fs.String("type","custom","voice, custom or command");_ = fs.Parse(args)
 dir:=".";if fs.NArg()>0{dir=fs.Arg(0)};if *name==""{*name=filepath.Base(filepath.Clean(dir))}
 m:=plugin.Manifest{Name:*name,Version:"0.1.0",Entry:"entry.lua",Type:*kind}
 if err:=plugin.ValidateManifest(m);err!=nil{fatalf("%v",err)}
 if err:=os.MkdirAll(filepath.Join(dir,"assets"),0755);err!=nil{fatalf("create project: %v",err)}
 if err:=os.MkdirAll(filepath.Join(dir,"scripts"),0755);err!=nil{fatalf("create project: %v",err)}
 writePluginFile(filepath.Join(dir,"manifest.yaml"),fmt.Sprintf("name: %q\nversion: %q\nentry: %q\ntype: %q\ndependencies: []\n",m.Name,m.Version,m.Entry,m.Type))
 writePluginFile(filepath.Join(dir,"entry.lua"),"-- Jarvis module entry point.\n-- Jarvis syscall bindings will be exposed by the host application.\nprint(\"Module loaded: "+m.Name+"\")\n")
 fmt.Printf("Created Jarvis module project in %s\n",dir)
}
func writePluginFile(path,content string){
 if _,err:=os.Stat(path);err==nil{fatalf("refusing to overwrite %s",path)}else if !os.IsNotExist(err){fatalf("check %s: %v",path,err)}
 if err:=os.WriteFile(path,[]byte(content),0644);err!=nil{fatalf("write %s: %v",path,err)}
}
func pluginBuild(args []string){
 fs:=flag.NewFlagSet("plugin build",flag.ExitOnError);out:=fs.String("o","","output .jarvis path");_ = fs.Parse(args)
 dir:=".";if fs.NArg()>0{dir=fs.Arg(0)}
 if err:=plugin.Build(dir,*out);err!=nil{fatalf("plugin build: %v",err)}
 if *out==""{*out=filepath.Join(dir,"dist","<module>-<version>.jarvis")}
 fmt.Printf("Built module archive in %s (default name uses manifest name/version)\n",*out)
}
func pluginRun(args []string){
 dir:=".";if len(args)>0{dir=args[0]}
 m,err:=plugin.LoadManifest(filepath.Join(dir,"manifest.yaml"));if err!=nil{fatalf("plugin run: %v",err)}
 fmt.Fprintf(os.Stderr,"Module %q (%s) validated, but execution is unavailable: the current Go CLI prototype has no Jarvis syscall bridge or Lua host runtime.\n",m.Name,m.Version)
 os.Exit(2)
}
