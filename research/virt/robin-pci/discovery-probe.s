# Fixed x86-64 Linux guest probe. argv[1] is the enumerated stub's resource5.
.intel_syntax noprefix
.text
.globl _start
_start:
    cmp qword ptr [rsp], 2
    jne io_error
    mov rdi, qword ptr [rsp + 16]
    mov esi, 0x101002
    xor edx, edx
    mov eax, 2
    syscall
    test rax, rax
    js io_error

    mov r8, rax
    xor edi, edi
    mov esi, 0x59000
    mov edx, 3
    mov r10d, 1
    xor r9d, r9d
    mov eax, 9
    syscall
    cmp rax, -4096
    ja io_error
    mov rbx, rax

    cmp dword ptr [rbx + 0x58184], 0x80000000
    jne no_ready
    mov eax, dword ptr [rbx + 0x378c]
    cmp eax, 8192
    jne wrong_size
    shl rax, 20
    sub rax, 65536
    mov r9, rax
    sub rsp, 10240
    xor r8d, r8d
    mov r10d, -1
next_word:
    mov eax, r9d
    or eax, 0x80000000
    mov dword ptr [rbx], eax
    mov rax, r9
    shr rax, 31
    cmp eax, r10d
    je read_word
    mov dword ptr [rbx + 0x18], eax
    mov r10d, eax
read_word:
    mov eax, dword ptr [rbx + 4]
    mov dword ptr [rsp + r8], eax
    add r8d, 4
    add r9, 4
    cmp r8d, 10240
    jne next_word

    mov edi, 1
    mov rsi, rsp
    mov edx, 10240
    mov eax, 1
    syscall
    cmp rax, 10240
    jne io_error
    xor edi, edi
    jmp exit
no_ready:
    mov edi, 40
    jmp exit
wrong_size:
    mov edi, 41
    jmp exit
io_error:
    mov edi, 42
exit:
    mov eax, 60
    syscall
