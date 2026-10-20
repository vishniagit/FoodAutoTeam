// This helper lives beside the lint tools and uses their declared TypeScript 6 parser.
const ts=require('typescript');
const attributeLabels=/^(?:title|label|description|caption|placeholder|aria-label|alt)$/;
const labels=/^(?:title|label|description|caption|placeholder|note|purpose|aria-label)$/;
function visibleFragments(source,fileName='view.tsx'){
 const tree=ts.createSourceFile(fileName,source,ts.ScriptTarget.Latest,true),found=new Map();
 function literals(node){
  if(!node)return[];
  if(ts.isStringLiteralLike(node))return[node];
  if(ts.isJsxExpression(node))return literals(node.expression);
  if(ts.isConditionalExpression(node))return [...literals(node.whenTrue),...literals(node.whenFalse)];
  if(ts.isBinaryExpression(node)&&node.operatorToken.kind===ts.SyntaxKind.PlusToken)return [...literals(node.left),...literals(node.right)];
  if(ts.isTemplateExpression(node))return [node.head,...node.templateSpans.flatMap(span=>[...literals(span.expression),span.literal])];
  if(ts.isParenthesizedExpression(node))return literals(node.expression);
  return[];
 }
 function inRequest(node){for(let parent=node.parent;parent;parent=parent.parent)if(ts.isCallExpression(parent)&&['api','fetch'].includes(parent.expression.getText(tree)))return true;return false}
 function add(node){
  const text=node.text??node.getText(tree);if(!text.trim()||/^\/?(?:https?:\/\/|api\/|v\d+\/)/i.test(text.trim()))return;
  const start=node.getStart(tree),end=node.getEnd();found.set(start+':'+end,{text,start,end,line:tree.getLineAndCharacterOfPosition(start).line+1});
 }
 function visit(node){
  if(ts.isJsxText(node))add(node);
  else if(ts.isJsxExpression(node)&&(ts.isJsxElement(node.parent)||ts.isJsxFragment(node.parent)))literals(node).forEach(add);
  else if(ts.isJsxAttribute(node)&&attributeLabels.test(node.name.getText(tree)))literals(node.initializer).forEach(add);
  else if(ts.isPropertyAssignment(node)&&(labels.test(node.name.getText(tree).replace(/['"]/g,''))||/[а-яё]/iu.test(node.initializer.getText(tree)))&&!inRequest(node))literals(node.initializer).forEach(add);
  else if(ts.isNewExpression(node)&&node.expression.getText(tree)==='Error')literals(node.arguments?.[0]).forEach(add);
  else if(ts.isCallExpression(node)&&/^(?:notify|setToast|setNotice|setError)$/.test(node.expression.getText(tree)))literals(node.arguments[0]).forEach(add);
  ts.forEachChild(node,visit);
 }
 visit(tree);return [...found.values()].sort((a,b)=>a.start-b.start);
}
module.exports={visibleFragments};
