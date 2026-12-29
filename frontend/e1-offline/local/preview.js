// Keep square images byte-identical. Show the actual centre crop before submission.
async function prepareImage(file) {
  const message='Chọn ảnh PNG hoặc JPEG hợp lệ, tối đa 10 MiB và 4096 px mỗi chiều.';
  requireValid(file && file.size>0 && file.size<=10485760 && ['image/png','image/jpeg'].includes(file.type),message);
  const header=new Uint8Array(await file.slice(0,8).arrayBuffer());
  requireValid((file.type==='image/png'?[137,80,78,71,13,10,26,10]:[255,216,255]).every((v,i)=>header[i]===v),message);
  const image=await createImageBitmap(file).catch(()=>null);
  requireValid(image,message);
  try {
    const {width:w,height:h}=image, side=Math.min(w,h);
    requireValid(side>0 && Math.max(w,h)<=4096,message);
    if(w===h)return {file,caption:file.name+' · '+side+' × '+side+' px'};
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=side;
    canvas.getContext('2d').drawImage(image,Math.floor((w-side)/2),Math.floor((h-side)/2),side,side,0,0,side,side);
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,file.type,.96));
    requireValid(blob && blob.size<=10485760,'Ảnh sau cắt quá lớn. Hãy chọn ảnh nhỏ hơn.');
    return {file:new File([blob],file.name,{type:blob.type}),caption:file.name+' · Cắt giữa '+side+' × '+side+' px'};
  } finally { image.close(); }
}
function previewImage(node,file){
  if(node.src)URL.revokeObjectURL(node.src);
  node.removeAttribute('src');
  node.hidden=!file;
  if(file)node.src=URL.createObjectURL(file);
}
