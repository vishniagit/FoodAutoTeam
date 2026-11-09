import type {PageDefinition} from '../model';
export const chatsPages:PageDefinition[]=[{href:'/chats',label:'Чаты',permission:'tasks.read',order:4,menuOrder:0,workspace:'chats',group:'groups',
 guide:{purpose:'Рабочая переписка и задачи из сообщений.',steps:['Выберите группу и прочитайте новые сообщения','Ответьте или прикрепите рабочие материалы','Создайте задачу из сообщения и проверьте её статус']},
 knowledge:{code:'guide-team',section:'chats'}}];
