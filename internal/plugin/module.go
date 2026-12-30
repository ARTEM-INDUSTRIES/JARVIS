package plugin

import (
 "archive/zip"
 "errors"
 "fmt"
 "io"
 "os"
 "path/filepath"
 "strings"

 "gopkg.in/yaml.v3"
)

const maxArchiveBytes int64 = 32 << 20
const maxExpandedBytes int64 = 128 << 20
const maxArchiveFiles = 2048

type Dependency struct {
 Repository string `yaml:"repository"`
 Version string `yaml:"version"`
}
type Manifest struct {
 Name string `yaml:"name"`
 Version string `yaml:"version"`
 Entry string `yaml:"entry"`
 Type string `yaml:"type"`
 Dependencies []Dependency `yaml:"dependencies"`
}

func LoadManifest(path string) (Manifest,error) {
 data,err:=os.ReadFile(path); if err!=nil{return Manifest{},fmt.Errorf("read manifest: %w",err)}
 var m Manifest
 if err:=yaml.Unmarshal(data,&m); err!=nil{return Manifest{},fmt.Errorf("parse manifest: %w",err)}
 if err:=ValidateManifest(m); err!=nil{return Manifest{},err}
 return m,nil
}
func ValidateManifest(m Manifest) error {
 if strings.TrimSpace(m.Name)=="" {return errors.New("manifest: name is required")}
 if strings.TrimSpace(m.Version)=="" {return errors.New("manifest: version is required")}
 if strings.TrimSpace(m.Entry)=="" {return errors.New("manifest: entry is required")}
 clean:=filepath.Clean(filepath.FromSlash(m.Entry))
 if filepath.IsAbs(m.Entry)||clean==".."||strings.HasPrefix(clean,".."+string(filepath.Separator)){return errors.New("manifest: entry must stay inside the module")}
 if clean!=filepath.FromSlash(m.Entry){return errors.New("manifest: entry path is not normalized")}
 switch m.Type {case "voice","custom","command": default:return fmt.Errorf("manifest: unsupported type %q",m.Type)}
 for i,d:=range m.Dependencies {if strings.TrimSpace(d.Repository)==""||strings.TrimSpace(d.Version)=="" {return fmt.Errorf("manifest: dependencies[%d] requires repository and pinned version",i)}}
 return nil
}
func Build(source,output string) error {
 root,err:=filepath.Abs(source);if err!=nil{return err}
 m,err:=LoadManifest(filepath.Join(root,"manifest.yaml"));if err!=nil{return err}
 if _,err:=os.Stat(filepath.Join(root,filepath.FromSlash(m.Entry)));err!=nil{return fmt.Errorf("entry file: %w",err)}
 if output=="" {output=filepath.Join(root,"dist",safeName(m.Name)+"-"+safeName(m.Version)+".jarvis")}
 out,err:=filepath.Abs(output);if err!=nil{return err}
 distDir:=filepath.Join(root,"dist");if out==root||(strings.HasPrefix(out,root+string(filepath.Separator))&&!strings.HasPrefix(out,distDir+string(filepath.Separator))){return errors.New("output must be outside the source tree or inside its dist directory")}
 if err:=os.MkdirAll(filepath.Dir(out),0755);err!=nil{return err}
 f,err:=os.Create(out);if err!=nil{return err}
 ok:=false;defer func(){_ = f.Close();if !ok{_ = os.Remove(out)}}()
 zw:=zip.NewWriter(f);count:=0
 err=filepath.Walk(root,func(path string,info os.FileInfo,walkErr error)error{
  if walkErr!=nil{return walkErr};rel,e:=filepath.Rel(root,path);if e!=nil{return e};if rel=="."{return nil}
  if info.Mode()&os.ModeSymlink!=0{return fmt.Errorf("symlink not allowed: %s",rel)}
  if info.IsDir(){if info.Name()==".git"||info.Name()=="dist"{return filepath.SkipDir};return nil}
  if !info.Mode().IsRegular(){return fmt.Errorf("unsupported file type: %s",rel)}
  count++;if count>maxArchiveFiles{return errors.New("too many module files")}
  h,e:=zip.FileInfoHeader(info);if e!=nil{return e};h.Name=filepath.ToSlash(rel);h.Method=zip.Deflate
  w,e:=zw.CreateHeader(h);if e!=nil{return e};in,e:=os.Open(path);if e!=nil{return e};_,copyErr:=io.Copy(w,in);closeErr:=in.Close();if copyErr!=nil{return copyErr};return closeErr
 })
 closeErr:=zw.Close();if err!=nil{return err};if closeErr!=nil{return closeErr};if err:=f.Close();err!=nil{return err};ok=true;return nil
}
func InspectArchive(path string)(Manifest,error){
 st,err:=os.Stat(path);if err!=nil{return Manifest{},err};if st.Size()>maxArchiveBytes{return Manifest{},errors.New("archive exceeds 32 MiB")}
 zr,err:=zip.OpenReader(path);if err!=nil{return Manifest{},err};defer zr.Close()
 if len(zr.File)>maxArchiveFiles{return Manifest{},errors.New("too many archive entries")}
 seen:=map[string]bool{};var total uint64;var mf *zip.File
 for _,f:=range zr.File{
  n:=filepath.ToSlash(f.Name);clean:=filepath.ToSlash(filepath.Clean(n))
  if strings.HasPrefix(n,"/")||strings.Contains(n,"\")||clean==".."||strings.HasPrefix(clean,"../")||clean!=n{return Manifest{},fmt.Errorf("unsafe archive path %q",n)}
  if seen[n]{return Manifest{},fmt.Errorf("duplicate archive path %q",n)};seen[n]=true
  total+=f.UncompressedSize64;if total>uint64(maxExpandedBytes){return Manifest{},errors.New("archive expands beyond 128 MiB")}
  if n=="manifest.yaml"{mf=f}
 }
 if mf==nil{return Manifest{},errors.New("root manifest.yaml is missing")}
 r,err:=mf.Open();if err!=nil{return Manifest{},err};data,readErr:=io.ReadAll(io.LimitReader(r,1<<20));closeErr:=r.Close()
 if readErr!=nil{return Manifest{},readErr};if closeErr!=nil{return Manifest{},closeErr}
 var m Manifest;if err:=yaml.Unmarshal(data,&m);err!=nil{return Manifest{},err};if err:=ValidateManifest(m);err!=nil{return Manifest{},err}
 if !seen[filepath.ToSlash(m.Entry)]{return Manifest{},fmt.Errorf("entry %q is missing from archive",m.Entry)}
 return m,nil
}
func safeName(s string)string{s=strings.ToLower(strings.TrimSpace(s));var b strings.Builder;for _,r:=range s{if r>='a'&&r<='z'||r>='0'&&r<='9'||r=='-'||r=='_'{b.WriteRune(r)}else if r==' '{b.WriteByte('-')}};if b.Len()==0{return "module"};return b.String()}
