export type Question = { id: string; title: string; category: "Technical" | "Behavioral" | "System Design"; topic: string; difficulty: "Beginner" | "Intermediate" | "Advanced"; prompt: string };
export const questions: Question[] = [
 { id:"q1", title:"Explain the difference between an array and a linked list.", category:"Technical", topic:"Data Structures", difficulty:"Beginner", prompt:"Explain memory layout, access, insertion and deletion trade-offs. Give a practical example." },
 { id:"q2", title:"How would you find the first non-repeating character?", category:"Technical", topic:"Problem Solving", difficulty:"Intermediate", prompt:"Describe a solution, complexity and edge cases before writing code." },
 { id:"q3", title:"Tell me about a time you handled a disagreement.", category:"Behavioral", topic:"Conflict", difficulty:"Intermediate", prompt:"Use Situation, Task, Action and Result. Focus on your own actions and a verifiable outcome." },
 { id:"q4", title:"Design a URL shortening service.", category:"System Design", topic:"Distributed Systems", difficulty:"Advanced", prompt:"Clarify requirements, estimate scale, design APIs and data model, then discuss bottlenecks." },
 { id:"q5", title:"What happens when you enter a URL in a browser?", category:"Technical", topic:"Computer Networks", difficulty:"Intermediate", prompt:"Walk through DNS, connection setup, TLS, HTTP, server processing and rendering." },
 { id:"q6", title:"Describe a project where you made a meaningful contribution.", category:"Behavioral", topic:"Ownership", difficulty:"Beginner", prompt:"Explain the context, your responsibility, decisions, actions and result without inventing metrics." },
 { id:"q7", title:"Explain time and space complexity of binary search.", category:"Technical", topic:"Algorithms", difficulty:"Beginner", prompt:"State the precondition, derive the complexity and discuss edge cases." },
 { id:"q8", title:"Design a rate limiter for an API.", category:"System Design", topic:"Scalability", difficulty:"Advanced", prompt:"Compare token bucket and sliding window, discuss distributed state and failure modes." }
];
