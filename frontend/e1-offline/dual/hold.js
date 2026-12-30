function requireValid(ok){ if(!ok) throw Error('image'); }
const field=document.getElementById('holdImage'), output=document.getElementById('holdPreview');
const caption=document.getElementById('holdCaption');
field.onchange=async()=>{
  const file=field.files[0];
  previewImage(output,null);
  caption.textContent='';
  if(!file)return;
  try{
    const result=await prepareImage(file);
    if(field.files[0]!==file)return;
    previewImage(output,result.file);
    caption.textContent=result.caption+' · Chỉ xem trên máy';
  }catch{
    if(field.files[0]===file)caption.textContent='Ảnh không hợp lệ. Chọn PNG hoặc JPEG đến 10 MiB và 4096 px mỗi chiều.';
  }
};
document.getElementById('holdPick').onclick=()=>field.click();
