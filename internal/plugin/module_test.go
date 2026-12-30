package plugin

import (
 "archive/zip"
 "os"
 "path/filepath"
 "testing"
)
func TestValidateManifest(t *testing.T){
 m:=Manifest{Name:"Demo",Version:"1.0.0",Entry:"entry.lua",Type:"custom"}
 if err:=ValidateManifest(m);err!=nil{t.Fatalf("valid manifest rejected: %v",err)}
 m.Entry="../outside.lua";if err:=ValidateManifest(m);err==nil{t.Fatal("traversal entry accepted")}
 m.Entry="entry.lua";m.Type="unknown";if err:=ValidateManifest(m);err==nil{t.Fatal("unknown type accepted")}
}
func TestBuildAndInspectArchive(t *testing.T){
 root:=t.TempDir()
 if err:=os.WriteFile(filepath.Join(root,"manifest.yaml"),[]byte("name: Demo\nversion: 1.0.0\nentry: entry.lua\ntype: custom\n"),0600);err!=nil{t.Fatal(err)}
 if err:=os.WriteFile(filepath.Join(root,"entry.lua"),[]byte("print('hello')"),0600);err!=nil{t.Fatal(err)}
 out:=filepath.Join(t.TempDir(),"demo.jarvis");if err:=Build(root,out);err!=nil{t.Fatal(err)}
 m,err:=InspectArchive(out);if err!=nil{t.Fatal(err)};if m.Name!="Demo"{t.Fatalf("unexpected manifest: %#v",m)}
}
func TestInspectRejectsZipSlip(t *testing.T){
 path:=filepath.Join(t.TempDir(),"bad.jarvis");f,err:=os.Create(path);if err!=nil{t.Fatal(err)}
 zw:=zip.NewWriter(f);w,err:=zw.Create("../escape");if err!=nil{t.Fatal(err)};_,_=w.Write([]byte("bad"));_=zw.Close();_=f.Close()
 if _,err:=InspectArchive(path);err==nil{t.Fatal("Zip Slip archive accepted")}
}
