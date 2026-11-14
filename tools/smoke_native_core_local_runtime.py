import ctypes,hashlib,json,os,pathlib,shutil,sqlite3,sys,time,uuid
root=pathlib.Path.cwd(); sys.path[:0]=[str(root/'src'),str(root/'tools')]
from wechat_decrypt_tool import native_core_broker as b,native_core_client as c,native_core_lease,native_core_local_runtime as local
from smoke_native_core_real_database import _delete_windows_device_key
future = 2208988800 if '--future-2040' in sys.argv else (1800000000 if '--future' in sys.argv else None)
if future is not None:
 time.time=lambda: future
 def set_bytes(kernel, handle, address, expected, replacement):
  from ctypes import wintypes
  assert local._read(kernel,handle,address,len(expected))==expected
  old=wintypes.DWORD(); ignored=wintypes.DWORD(); count=ctypes.c_size_t(); data=ctypes.create_string_buffer(replacement)
  assert kernel.VirtualProtectEx(handle,address,len(replacement),0x40,ctypes.byref(old))
  try:
   assert kernel.WriteProcessMemory(handle,address,data,len(replacement),ctypes.byref(count)) and count.value==len(replacement)
   assert kernel.FlushInstructionCache(handle,address,len(replacement))
  finally: assert kernel.VirtualProtectEx(handle,address,len(replacement),old.value,ctypes.byref(ignored))
 def fake_clock(handle,base,thunk,cave,original):
  kernel,_,_=local._windows_api(); code=b'\x48\xb8'+(future*10000000).to_bytes(8,'little')+b'\xc3\x90'
  set_bytes(kernel,handle,base+cave,b'\xcc'*12,code)
  jump=b'\xe9'+(cave-thunk-5).to_bytes(4,'little',signed=True)+b'\x90'
  set_bytes(kernel,handle,base+thunk,original,jump)
 original_loader=c.NativeCoreClient.__init__.__kwdefaults__['_library_loader']
 def test_loader(path):
  lib=original_loader(path); kernel,_,_=local._windows_api(); handle=kernel.GetCurrentProcess()
  if local._read(kernel,handle,lib._handle+0x1b7f3,1)==b'\xff': fake_clock(handle,lib._handle,0x1b7f3,0x1434,bytes.fromhex('ff25af290000'))
  return lib
 c.NativeCoreClient.__init__.__kwdefaults__['_library_loader']=test_loader
 original_resume=local.patch_and_resume_broker
 def test_resume(process):
  kernel,nt,w=local._windows_api()
  class Info(ctypes.Structure): _fields_=[('r1',ctypes.c_void_p),('peb',ctypes.c_void_p),('r2',ctypes.c_void_p*2),('pid',ctypes.c_void_p),('r3',ctypes.c_void_p)]
  h=w.HANDLE(int(process._handle)); info=Info(); assert nt.NtQueryInformationProcess(h,0,ctypes.byref(info),ctypes.sizeof(info),None)==0
  base=int.from_bytes(local._read(kernel,h,info.peb+0x10,8),'little')
  fake_clock(h,base,0x120555,0x1862,bytes.fromhex('ff2585400000'))
  original_resume(process)
 local.patch_and_resume_broker=test_resume
src=root/'output'/'source-native-runtime'; base=root/'output'/'rea-tools'/'integration'; native=base/'native'; dbdir=base/'db'; native.mkdir(parents=True,exist_ok=True); dbdir.mkdir(parents=True,exist_ok=True)
for name in ('wechatdb_client.dll','wechatdb_broker.exe','wechatdb_native_build.json'): shutil.copy2(src/name,native/name)
manifest=json.loads((native/'wechatdb_native_build.json').read_text(encoding='utf-8')); now=int(time.time())
if future is None:
 manifest['buildIssuedAtUnix']=now-60*86400; manifest['buildExpiresAtUnix']=now-15*86400; (native/'wechatdb_native_build.json').write_text(json.dumps(manifest),encoding='utf-8')
assert manifest['buildExpiresAtUnix'] < now
initial={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in native.iterdir()}; db=dbdir/'sample.db'
with sqlite3.connect(db) as conn: conn.execute('CREATE TABLE IF NOT EXISTS sample (v INTEGER)'); conn.execute('DELETE FROM sample'); conn.execute('INSERT INTO sample VALUES (42)')
sys.path.insert(0,str(root/'tests'))
from test_wechat_decrypt_key_modes import _encrypt_page
plain=dbdir/'reserved-plain.db'; encrypted=dbdir/'encrypted.db'
if plain.exists(): plain.unlink()
sql=ctypes.CDLL(str(pathlib.Path(sys.base_prefix)/'DLLs'/'sqlite3.dll'))
sql.sqlite3_open.argtypes=[ctypes.c_char_p,ctypes.POINTER(ctypes.c_void_p)]; sql.sqlite3_open.restype=ctypes.c_int
sql.sqlite3_file_control.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int,ctypes.c_void_p]; sql.sqlite3_file_control.restype=ctypes.c_int
sql.sqlite3_exec.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p]; sql.sqlite3_exec.restype=ctypes.c_int
sql.sqlite3_close.argtypes=[ctypes.c_void_p]; sql.sqlite3_close.restype=ctypes.c_int
handle=ctypes.c_void_p(); assert sql.sqlite3_open(str(plain).encode('utf8'),ctypes.byref(handle))==0
reserve=ctypes.c_int(80); assert sql.sqlite3_file_control(handle,b'main',38,ctypes.byref(reserve))==0
assert sql.sqlite3_exec(handle,b'PRAGMA page_size=4096; CREATE TABLE sample(v INTEGER); INSERT INTO sample VALUES (123);',None,None,None)==0
assert sql.sqlite3_close(handle)==0
raw=plain.read_bytes(); assert raw[20]==80 and len(raw)%4096==0
key=bytes(range(32)); salt=bytes(range(16)); encrypted.write_bytes(b''.join(_encrypt_page(key,raw[i:i+4096],i//4096+1,salt,bytes([i//4096+1])*16) for i in range(0,len(raw),4096)))
name='LifeArchiveProject.WeChatDB.Native.RealSmoke.'+uuid.uuid4().hex
os.environ.update({c.ENV_SOURCE_NATIVE_CORE_DIR:str(native),b.ENV_NATIVE_CORE_BROKER:str(native/'wechatdb_broker.exe'),c.ENV_NATIVE_CORE_LIBRARY:str(native/'wechatdb_client.dll'),b.ENV_NATIVE_CORE_DEVICE_KEY_NAME:name,'WECHAT_TOOL_DATA_DIR':str(base/'data')})
try:
 b.ensure_native_core_broker(database_root=dbdir); client=c.get_native_core_client(); status=client.get_status(); assert status.license_state==c.NativeCoreLicenseState.BUILD_ACTIVE and status.feature_bits&1
 assert client.build_manifest.build_expires_at_unix>now
 assert client.build_manifest.build_expires_at_unix>now+9*365*86400
 native_core_lease._schedule_heartbeat=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('unexpected heartbeat'))
 assert native_core_lease.refresh_native_core_lease(client,c.NativeCoreFeature.DATABASE_READ).refreshed is False
 with client.open_database(db,key_mode=c.NativeCoreDatabaseKeyMode.PLAINTEXT) as d:
  with d.open_query('SELECT v FROM sample') as q: assert list(q.fetch().records())==[{'v':42}]
 with client.open_database(encrypted,key=key,key_mode=c.NativeCoreDatabaseKeyMode.RAW) as d:
  with d.open_query('SELECT v FROM sample') as q: assert list(q.fetch().records())==[{'v':123}]
 payload=b'{"schemaVersion":1,"exportId":"local-smoke"}'
 envelope=client.seal_export_manifest('local-smoke',payload)
 assert envelope.startswith(b'WES2')
 print('PASS expired manifest, plaintext and encrypted synthetic queries and verified WES2 export')
finally:
 c.close_native_core_client(); b.stop_native_core_broker(); _delete_windows_device_key(name)
 assert initial=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in native.iterdir()}
 print('PASS native files unchanged')
