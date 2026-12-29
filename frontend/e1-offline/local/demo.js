;(()=>{
const preview=$('preview'), submit=$('analyze'), choose=$('choose');
let selected=null, preparing=false;
function readyText(){
  if(cloudMode&&!cloud.logged())return;
  choose.querySelector('h2').textContent='Chọn hoặc kéo ảnh vào đây';
  choose.querySelector('p').textContent='PNG hoặc JPEG · Tối đa 10 MiB, 4096 px mỗi chiều · Ảnh chữ nhật sẽ được cắt vuông ở giữa';
}
readyText();
async function selectFile(file){
  if(preparing||busy||active||(cloudMode&&!cloud.logged()))return;
  preparing=true;
  selected=null;
  submit.hidden=true;
  $('notice').hidden=true;
  previewImage(preview,null);
  $('pick').disabled=$('example').disabled=$('sessionButton').disabled=true;
  try{
    const result=await prepareImage(file);
    selected=result.file;
    previewImage(preview,selected);
    choose.querySelector('h2').textContent='Xem trước ảnh phân tích';
    choose.querySelector('p').textContent=result.caption;
    submit.hidden=false;
    $('pick').textContent='Đổi ảnh';
  }catch(e){readyText();info(e.message)}
  finally{
    $('file').value='';
    $('pick').disabled=$('example').disabled=$('sessionButton').disabled=false;
    preparing=false;
  }
}
$('file').onchange=()=>{if($('file').files.length)selectFile($('file').files[0])};
submit.onclick=async()=>{
  if(!selected||busy||preparing)return;
  submit.disabled=true;
  submit.textContent='Đang phân tích…';
  try{await runImage(selected)}
  finally{submit.disabled=false;submit.textContent='Phân tích AI'}
};
for(const type of ['dragover','drop'])window.addEventListener(type,e=>e.preventDefault());
choose.ondragover=()=>choose.classList.add('dragging');
choose.ondragleave=()=>choose.classList.remove('dragging');
choose.ondrop=e=>{
  choose.classList.remove('dragging');
  if(e.dataTransfer.files.length===1)selectFile(e.dataTransfer.files[0]);
  else info('Mỗi lần chọn một ảnh.');
};
})();
